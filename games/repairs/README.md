# Published game repair source

The catalog stores complete versioned packages. These diffs preserve the
changed source for games whose full packages are maintained in the catalog.

### Stack Duel v2

Export [pinned v1](https://buildplay.fun/games/3988e799-53c0-4e22-8049-7ae8e94cf5da/versions/1)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from the
remaining presentation fields, `translations.json` without synthesized
English, and `ui-instructions.txt` from `game_ui_rules`. Use sorted
two-space UTF-8 JSON and one final LF in each file. Apply
[the repair](stack-duel-v1.patch) with `patch -p1 --fuzz=0`. The checked-in
authoring package can be rebuilt with `python3 tools/build_stack_duel.py`.

BuildPlay's turn-based variant has two to four players on a shared 8×10
board. Each cleared row earns one point for the mover. The highest score
wins when the next piece has no legal placement, with a draw for tied
leaders. The compact board highlights legal columns, previews the landing,
names the active player, and shows the previous turn and its points.
[Tetris publisher rules for the underlying block and row-clear mechanics](https://play.tetris.com/about)

### Whot! v2

Export [pinned v1](https://buildplay.fun/games/53e45500-7dae-4cc7-bee1-3aaa02cd4abb/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
`presentation.json` from the remaining presentation fields, and
`ui-instructions.txt` from `game_ui_rules`. Export `translations.json`
without synthesized English and take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/8c99f858/games/declarative/whot.json).
Use sorted two-space UTF-8 JSON and one final LF in every file.
Apply [the repair](whot-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the embedded presentation with
`python3 tools/build_archived_pile_games.py whot`.

The 2–6-player BuildPlay variant uses the Nigerian deck and special cards.
It keeps the open lead, six-card deal, and 200-turn hand-point limit.
The star 8 skips up to two opponents. The compact board shows the current
match condition, draw penalties, legal cards, the last public action, and
the score when the turn limit decides the outcome.
[Pagat's Nigerian Whot rules](https://www.pagat.com/com/whot.html#nigerian)

### Biblios v2

Export [pinned v1](https://buildplay.fun/games/3ee92652-d233-4309-9c14-022e5b24efe8/versions/1)
as `server.js`, `ui.js` from `declarative_ui.ui_code`, and
`presentation.json` from the remaining presentation fields. Export
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui-instructions.txt` from `game_ui_rules`.
Take `unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/696fb339/games/declarative/biblios.json).
Use sorted two-space UTF-8 JSON with LF line endings and one final newline.
Apply [the repair](biblios-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the embedded reducer in the [authoring package](../declarative/biblios.json)
with `python3 tools/build_archived_auction_games.py biblios`.

The 2–4-player BuildPlay variant keeps four public draft rounds and four
coin auctions with fixed category values. Bids continue until a single
bidder remains, with passes lasting through the lot. The earliest letter
breaks equal category totals. The board shows draft progress, legal book
and bid actions, public auction feedback, private library totals, and final
category awards. [IELLO rules](https://playheavenlygames.com/wp-content/uploads/2023/05/ed90b-biblios_rules.pdf)

### Daifugo v2

Export [pinned v1](https://buildplay.fun/games/dbd12ef7-d087-46e8-948a-c3ca657cb0de/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
`presentation.json` from the remaining presentation fields,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules`. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/8768a1795a1274dc0812fd85c5e955befc0286c2/games/declarative/daifugo.json).
Use sorted, two-space UTF-8 JSON and one final LF per file. Apply
[the repair](daifugo-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
bundled reducer with `python3 tools/build_archived_shedding.py daifugo`.

BuildPlay keeps its one-round, three-player variant with one joker, a 3♠
opening, natural-eight cuts, sequence skips, and revolutions that take effect
when the pile clears. The full hand stays visible. The board shows the turn,
legal selections, the last action, rank changes and final places. When the
remaining opponent passes after a sequence skip, the sequence player leads
a fresh pile.
[Pagat's Daifugo rules and variants](https://www.pagat.com/climbing/daifugo.html) ·
[Japan Daifugo Federation rulebook](https://daifugojapan.com/rule-book)

### 1830 v2

Export [pinned v1](https://buildplay.fun/games/6b586dd4-724c-418f-a5e4-051fda8c010a/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `all-state-public.json`,
and `ui-instructions.txt` from `game_ui_rules`. Take `unit-tests.json`
from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/2ba4bdfd9e0a717cfda2f460ad25f5fbce864af7/games/declarative/railway_1830.json).
Use sorted, two-space UTF-8 JSON and end each file with one LF.
Apply [the repair](railway-1830-v1.patch) with `patch -p1 --fuzz=0`.

The BuildPlay variant keeps four stock and operating rounds, four companies
with fixed share prices, and eight cities. The board names the operating
company, shows purchase prices, marks legal tracks, and reports the latest
move, dividend and final wealth. Every viewer receives the public board and
legal options, and only the active seat can act.
[Lookout Games rules for the revised board game](https://www.lookout-spiele.de/upload/en_1830re.html_Rules_1830-RE_EN.pdf)

### Fallout: The Board Game v2

Export [pinned v1](https://buildplay.fun/games/e42f17cd-38c6-4322-bcf3-b6eccefa8c5b/versions/1)
as `server.js` from `server_code` and `ui.js` from `declarative_ui.ui_code`.
Take `presentation.json` (without `ui_code`), `translations.json`,
`unit-tests.json`, and `all-state-public.json` from the corresponding fields
in the [v1 authoring package](https://github.com/yoav-zibin/course/blob/432d118c9abbd5327fb9add6a8fc20db7358bc12/games/declarative/fallout_the_board_game.json).
Use two-space UTF-8 JSON in source key order and end each file with one LF.
Preserve embedded line endings in the JavaScript. Apply
[the repair](fallout-the-board-game-v1.patch) with `patch -p1 --fuzz=0`.

BuildPlay's two- or three-player cooperative variant uses one action per
player and shared progress, health, and shields. The board names the active
player, describes the actions, reports the latest action and retaliation,
and distinguishes goal completion, health loss, and the round limit.
Health bottoms out at zero, and pass-and-play can show the shared board
between turns.
[Fantasy Flight base rules](https://images-cdn.fantasyflightgames.com/filer_public/76/1a/761a5a45-2e93-47bb-be7b-2ea61e6469a3/zx02_rules_reference.pdf) ·
[Atomic Bonds cooperative rules](https://images-cdn.fantasyflightgames.com/filer_public/8c/a1/8ca189ab-e871-4af6-b744-0489a3b32ad6/zx05_cooperative_card_pack_rules.pdf)

For v3, export `ui.js` from the [pinned v2 presentation](https://buildplay.fun/games/e42f17cd-38c6-4322-bcf3-b6eccefa8c5b/versions/2)
with a final LF and apply [the v2 repair](fallout-the-board-game-v2.patch)
with `patch -p1 --fuzz=0`. The decorative cards are passive so a tap reaches
the action target underneath.

### Dominion: Nocturne v2

Export [pinned v1](https://buildplay.fun/games/8320da1f-b123-48bb-adf7-4ce34b3ba720/versions/1).
Use `server_code` as `server.js`, `declarative_ui.ui_code` as `ui.js`,
and the rest of `declarative_ui` as `presentation.json`. Use the stored
import's `unit_tests` as `unit-tests.json`, and translations without
synthesized English as `translations.json`. Export `game_logic_rules`
and `game_ui_rules` as `rules.txt` and `ui-instructions.txt`.
Use sorted two-space UTF-8 JSON and one final LF for each file.
Apply [the repair](dominion-nocturne-v1.patch) with `patch -p1 --fuzz=0`.

The two-to-four-player variant keeps the fixed supply, simplified Ghost Town
and Monastery effects, three recurring Boons, and immediate supply endings.
Played cards stay out of the discard until cleanup, so Ghost Town cannot
draw itself. The board groups hand copies and shows purchase costs, legal
actions, the active player, public move feedback, and the final scores.
[Rio Grande Games Nocturne rules](https://www.riograndegames.com/wp-content/uploads/2022/03/Dominion-Rules-Nocturne.pdf) ·
[Dominion base game](https://www.riograndegames.com/games/dominion/)

### Dominion: Nocturne v3

Export `server_code` from [pinned v2](https://buildplay.fun/games/8320da1f-b123-48bb-adf7-4ce34b3ba720/versions/2)
as `server.js` and apply [the shuffle repair](dominion-nocturne-v2-shuffle.patch)
with `patch -p1 --fuzz=0`. Opening decks and discard reshuffles use the
match random stream.

### Yaniv v2

Export [pinned v1](https://buildplay.fun/games/1724a9f7-cee8-4c00-b1fe-d4326163cd47/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and
`ui-instructions.txt` from `game_ui_rules`. Take `unit-tests.json` from
the [v1 authoring package](https://github.com/yoav-zibin/course/blob/178527fe322653939d3eaf6e5e40f764497ce634/games/declarative/yaniv.json).
Use sorted two-space UTF-8 JSON with LF endings and a final newline. Apply
[the repair](yaniv-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
bundled reducer with `python3 tools/build_archived_meld_actions.py yaniv`.

The board shows the hand total, ordered discard, legal draw sources, and
both hands and their scores after a call. The rules expose the last draw's
public source for feedback. BuildPlay keeps its two-player seven-point
variant, including the Asaf penalty and the exact 100 and 200 reductions.
[Pagat](https://www.pagat.com/draw/yaniv.html) ·
[Bullets Playing Cards](https://bulletscards.com/pages/backpackers-playing-cards-games)

### Yote v2

Export [pinned v1](https://buildplay.fun/games/f7955bff-d213-4a08-a3a7-ae2b558adda7/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and
`ui-instructions.txt` from `game_ui_rules`. Take `unit-tests.json` from
the [v1 authoring package](https://github.com/yoav-zibin/course/blob/b7ab9c0ba4e34dced96bb28e229c7d5f7e4cf1e8/games/declarative/yote.json).
Use sorted two-space UTF-8 JSON and end each file with one LF. Apply
[the repair](yote-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
[authoring package](../declarative/yote.json) with
`python3 tools/build_archived_chess_family.py yote`.

The board exposes reserve placements and movable stones together, guides
the required second capture, and records the last move for board feedback
and replay. BuildPlay keeps its five rows, six columns, twelve stones each,
one jump per turn, loss when blocked, and 300-turn draw.
[UC Berkeley GamesCrafters](https://gamescrafters.berkeley.edu/games.php?game=yote) ·
[LuduScience rulebook](https://www.luduscience.com/regras/yote.pdf)

### Tak v5

Export the [pinned v4 package](https://buildplay.fun/games/11eadbfd-1a96-4881-b31a-4a684860dd32/versions/4).
Use `server_code` as `server.js`, `declarative_ui.ui_code` as `ui.js`, and the
remaining `declarative_ui` fields as `presentation.json`. Export the existing
`unit_tests` as `unit-tests.json`, translations without synthesized English
as `translations.json`, and the rules and UI instructions as `rules.txt` and
`ui-instructions.txt`. Use sorted two-space UTF-8 JSON with LF endings and a
final newline. Apply [the repair](tak-v4.patch) with `patch -p1 --fuzz=0`.

BuildPlay retains two-player 5×5 play with 21 stones, one capstone per player,
no komi, and a 250-move limit. Each player opens by placing the opponent's flat
stone. Capstones contribute to roads and score zero in a flat-count finish.
The board highlights legal moves, marks drafted drops and the last move,
and displays the winning road or flat count at the finish.
[Publisher rules](https://crabfragmentlabs.com/tak) ·
[US Tak Association rules](https://ustak.org/play-beautiful-game-tak/)

### Medina v2

Export [pinned v1](https://buildplay.fun/games/bbad2d78-c567-4b0a-9b35-41d481619d07/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_logic_rules`,
`game_ui_rules`, `tutorial_text`, and `tutorial_html` as `rules.txt`,
`ui-instructions.txt`, `tutorial.txt`, and `tutorial.html`. Take
`unit-tests.json` from [the v1 authoring package](https://github.com/yoav-zibin/course/blob/55a6a77/games/declarative/medina.json).
Use sorted two-space UTF-8 JSON and end each file with one LF. Apply
[the repair](medina-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
[authoring package](../declarative/medina.json) with
`python3 tools/build_archived_economy_games.py medina`.

Short Medina keeps its 6×6 city, two placements per turn, market stalls, and
34-placement cap. The board gives each tool its own legal highlights, marks
palace ownership and the last placement, and shows points throughout the match.
A block cannot connect to a closed palace. Equal-size palaces leave the
largest-palace bonus with the earlier claim.
[2014 publisher rulebook](https://world-of-board-games.com.sg/docs/Medina2ed.pdf#page=2)

### Unstable Unicorns v2

Export [pinned v1](https://buildplay.fun/games/f674ec4c-7d50-47d0-ae78-4d8925ba4198/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_logic_rules` and
`game_ui_rules` as `rules.txt` and `ui-instructions.txt`. Take `unit-tests.json`
from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/55a6a770e0d18b4a599b1dcbe4d0822331354635/games/declarative/unstable_unicorns.json).
Use sorted two-space UTF-8 JSON, LF endings and a final newline. Apply
[the repair](unstable-unicorns-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/unstable_unicorns.json) with
`python3 tools/build_archived_collection_cards.py unstable_unicorns`.

The simplified 40-card variant keeps its five-unicorn goal, protected Babies
and the option to pass after drawing. The board shows legal cards, named
spell targets, stable progress, public action feedback and the reason for
the result. Computer spells target the eligible rival with the largest stable.
[Publisher's second-edition rules](https://news.lincc.org/sites/default/files/lot-manuals/unstable%20unicorns%20card%20game%20rule%20book%202nd%20edition.pdf)

### Mexico v2

Export [pinned v1](https://buildplay.fun/games/a67f255a-fe36-4f01-b6ac-7989c9473077/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use `unit_tests` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/630bb9dacba61971e3511e53d2675fd3f42ad653/games/declarative/mexico.json)
as `unit-tests.json`. Write sorted two-space UTF-8 JSON and end each file
with one LF. Apply [the repair](mexico-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/mexico.json) with
`python3 tools/build_archived_dice_games.py mexico`.

The two-player variant keeps four starting chips, the leader's roll limit,
free replays on ties, and a double penalty for a kept 21. The board shows both
kept results and the actual chip loss after settlement, including at match end.
The computer keeps a result that already ties or beats the lead roll.
[Tactic dice rules](https://www.tactic.net/site/rules/UK/02480.pdf#page=2) ·
[Nordic Dice Games](https://nordicdicegames.com/games/mexico)

### Cosmic Wimpout v2

Export [pinned v1](https://buildplay.fun/games/b66852b8-b7f5-4277-a82b-f2c9bc10d86e/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `description`,
`game_logic_rules`, `game_ui_rules`, `tutorial_text`, and `tutorial_html` as
`description.txt`, `rules.txt`, `ui-instructions.txt`, `tutorial.txt`, and
`tutorial.html`. Take `unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/bc4e614d65da1ddd6137832318dc0e905b77035b/games/declarative/cosmic_wimpout.json).
Use sorted two-space UTF-8 JSON, LF endings, and a final newline. Apply
[the repair](cosmic-wimpout-v1.patch) with `patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/cosmic_wimpout.json) with
`python3 tools/build_archived_dice_games.py cosmic_wimpout`.

BuildPlay keeps its two-player race to 300, 35-point opening, and restriction
on banking to the same total as the opponent. The table shows legal roll and
bank actions, highlights scoring cubes, and explains compulsory rerolls and
results. A Freight Train requires five natural matches, and the Flash clearing
rule applies before the new roll can score or end the game.
[Publisher overview](https://cosmicwimpout.com/) ·
[Rules leaflet](https://c.tabletopia.com/games/cosmic-wimpout/rules/cosmic-wimpout-rules/en)

### Rock Paper Scissors v1

Export [pinned v1](https://buildplay.fun/games/58cef656-7b02-4952-b400-3d922f73bb10/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Use sorted two-space UTF-8 JSON and LF endings
with a final newline. Apply [the repair](rock-paper-scissors-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
The [authored reducer](../declarative/rock_paper_scissors_ui.js) follows the
`WORDS` declaration in the [bundled package](../declarative/rock_paper_scissors.json).

The table explains the secret-choice phase, exposes the score target and
explains each revealed pair. BuildPlay keeps the first-to-two format and
simultaneous reveal, with a draw after 15 rounds if neither player has won.
[World Rock Paper Scissors Association](https://wrpsa.com/how-to-play)


### Rock Paper Scissors v2

Export `declarative_ui.ui_code` from
[pinned v2](https://buildplay.fun/games/58cef656-7b02-4952-b400-3d922f73bb10/versions/2)
as `ui.js`. Apply [the repair](rock-paper-scissors-v2.patch) with
`patch -p1 --fuzz=0` and restore the file to `declarative_ui.ui_code`.
Revealed throws are display-only so the three throw buttons are the only
game actions.

### Gift Trap v1

Export [pinned v1](https://buildplay.fun/games/b949a0af-bdc3-4f6c-91de-e4383a9abc80/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `ui-instructions.txt` from
`game_ui_rules`, and `translations.json` without synthesized English. Use sorted
two-space UTF-8 JSON and LF endings with a final newline. Apply
[the repair](gift-trap-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
checked-in package with `python3 tools/build_archived_party_games.py gift_trap`.

The table identifies the chooser and guessers, shows both choices during
waiting turns, and displays the revealed answer and points from the last round.
The BuildPlay variant rotates the chooser through three or four seats twice
and awards one point for each correct guess or each miss by another player.
The boxed game's rulebook describes separate giving and receiving score tracks.
[GiftTRAP rulebook](https://www.world-of-board-games.com.sg/docs/GiftTrap.pdf#page=3) ·
[Spiel des Jahres](https://www.spiel-des-jahres.de/en/games/gift-trap/)

### Vändtia v1

Export [pinned v1](https://buildplay.fun/games/a1a96d4e-f0e2-45e5-bf3a-9d80ec24e5a6/versions/1)
as `ui.js`, `server.js`, `presentation.json` without `ui_code`,
`ui-instructions.txt` from `game_ui_rules`, and `translations.json` without
synthesized English. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/52136fd/games/declarative/vandtia.json).
Use sorted two-space UTF-8 JSON and LF endings with a final newline. Apply
[the repair](vandtia-v1-player-repair.patch) with `patch -p1 --fuzz=0`.
Regenerate the checked-in reducer with `python3 tools/build_archived_shedding.py vandtia`.

The compact table highlights legal cards and displays setup instructions, the
last action, stock and pile counts, cards remaining, and the outcome. The
computer can play a subset of a pair or larger set when the full set would
violate the final-card restriction. This retains BuildPlay's two-seat variant
with optional setup swaps, immediate row reveals, 2s and 10s, four-of-a-kind
clears, and a 600-move limit.
[Pagat's account from Dan Glimne](https://www.pagat.com/beating/vandtia.html) ·
[Swedish Bridge Federation variant](https://www.svenskbridge.se/sites/default/files/group_page/field_sb_upload/vandtia.pdf)

### Chancellor Chess v2

Export [pinned v1](https://buildplay.fun/games/4d76a1fa-3630-4a07-8f0f-2c86cc64e252/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and
`ui-instructions.txt` from `game_ui_rules`. Get `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/108b126/games/declarative/chancellor_chess.json).
Use sorted two-space UTF-8 JSON, LF endings and a final newline. Apply
[the repair](chancellor-chess-v1-player-repair.patch) with `patch -p1 --fuzz=0`
and restore `ui.js` to `declarative_ui.ui_code`. Regenerate the checked-in
bundle with `python3 tools/build_archived_chess_family.py chancellor_chess`.

The 9×9 opening follows Foster's piece order, with the chancellor on the
f-file and bishops on opposite colors. An en passant square distinguishes
a repeated position only when the capture is legal. BuildPlay uses symmetrical
two-square castling and retains its automatic draws, including the 160-ply
limit. The board shows legal pieces and destinations, the active color,
check, the last move, named promotion choices, and the result.
[Foster's original rules](https://upload.wikimedia.org/wikipedia/commons/6/63/Chancellor_chess%3B_%28IA_chancellorchess00fost%29.pdf#page=17) ·
[FIDE Laws, article 9.2.3](https://handbook.fide.com/chapter/E012023).

### Five Hundred v2

Export [pinned v1](https://buildplay.fun/games/d6ed7753-a0a0-4e7e-8953-5bf26c556096/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
and `translations.json` without synthesized English. Save `game_ui_rules`
as `ui-instructions.txt`. Get `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/108b126/games/declarative/five_hundred.json).
Use sorted two-space UTF-8 JSON, LF endings and a final newline.
Apply [the repair](five-hundred-v1.patch) with `patch -p1 --fuzz=0`
and restore `ui.js` to `declarative_ui.ui_code`. Run
`python3 tools/build_archived_trick_games.py five_hundred` to bundle the
authored [rules](../declarative/five_hundred_server.js) and
[reducer](../declarative/five_hundred_ui.js).

The table shows partners and their trick totals, the high bid and passing
player, the remaining kitty discards, and the last completed trick. The
winner and contract result stay on the board beside the closing trick.
BuildPlay plays one deal with one bid or pass per seat, a six-trick fallback
when all pass, and one of the four trump suits. Its 43-card deck, three-card
kitty, joker and bowers, and follow-suit rules follow Australian partnership
play. [Pagat](https://www.pagat.com/euchre/500.html) and
[Australian Card Games](https://australiancardgames.com.au/500-game/).

### Kayles (13 pins) v2

Export [pinned v1](https://buildplay.fun/games/612303be-4a72-4359-bce0-cab5f649f5e2/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `ui-instructions.txt`
from `game_ui_rules`, and `translations.json` without the English entry.
Use sorted two-space UTF-8 JSON with LF endings and a final newline per file.
Apply [the repair](kayles-13-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/kayles_13.json) with
`python3 tools/build_archived_line_games.py kayles_13`.

The lane folds at pins 7 and 8 and marks the legal neighbors of the selected
pin. The board names the player on turn and shows the last removal and
winner. The 13-pin normal-play rules still require original adjacency for a
pair and award the win to the player who removes the last pin.
[Berkeley GamesCrafters](https://gamescrafters.berkeley.edu/site-legacy-archive-sp20/games.php?game=kayles)

### Dots and Boxes (3×3) v2

Export [pinned v1](https://buildplay.fun/games/fe1b356a-fc75-4064-b29d-0c9f5519f07e/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules`. Get `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/108b126/games/declarative/dots_boxes_3x3.json).
Use sorted two-space UTF-8 JSON, LF endings and a final newline.
Apply [the repair](dots-and-boxes-3x3-v1.patch) with `patch -p1 --fuzz=0`
and restore `ui.js` to `declarative_ui.ui_code`. Run
`python3 tools/build_archived_dots.py` to bundle the
[reducer source](../declarative/dots_boxes_3x3_ui.js) in the authoring package.

The compact board highlights open sides, names the active seat, and shows
individual scores, box owners and the winner. The outlined latest line
and extra-turn message explain the result of a move. This two-seat variant
uses four by four dots and nine boxes. One line can claim both adjacent
boxes, and a scoring player goes again while edges remain.
[ThinkFun rules](https://legacy.thinkfun.com/wp-content/uploads/2015/10/GameNightMats-EDU0001-DotsandBoxesChallenges.pdf#page=1)
and [Buzzard and Ciere’s account of standard play](https://math.colgate.edu/~integers/og8/og8.pdf#page=1).

### Dots and Boxes (3×3) v3

Export `declarative_ui.ui_code` from
[pinned v2](https://buildplay.fun/games/fe1b356a-fc75-4064-b29d-0c9f5519f07e/versions/2)
as `ui.js` with LF endings and a final newline. Apply
[the repair](dots-and-boxes-3x3-v2.patch) with `patch -p1 --fuzz=0`.
Each open side uses a polygon with measurable bounds for its labeled
interaction target. Rebuild the bundle with `python3 tools/build_archived_dots.py`.

### Put v2

Export [pinned v1](https://buildplay.fun/games/b58e8007-dd7c-4b51-893d-46b84fa1f4ef/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui-instructions.txt` with a final LF. Use sorted two-space UTF-8 JSON with
a final LF. Apply [put-v1-player-repair.patch](put-v1-player-repair.patch)
with `patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
Rebuild the authored reducer in [put.json](../declarative/put.json) with
`python3 tools/build_archived_trick_games.py put`.

The two-player game uses the seventeenth-century rank order and plays to five.
A player can call Put before a lead or a reply. BuildPlay also permits
voluntary folds before a Put is accepted and ends a hand when either player
takes two tricks. The compact table explains the stakes of a Put, identifies
whose turn it is, and keeps the closing trick visible across a fresh deal.
[Pagat’s account of Cotton and Willughby](https://www.pagat.com/put/put.html).

### Marseillais Chess v2

Export [pinned v1](https://buildplay.fun/games/857ae766-2e09-4ba5-86b9-2960adc43940/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Take `unit_tests.json`
and `text.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/marseillais_chess.json).
The text fields are `description`, `rules`, `tutorial`, and
`ui_instructions`. Use sorted two-space UTF-8 JSON with a final LF and
preserve JavaScript line endings. Apply
[the repair](marseillais-chess-v1-player-repair.patch) with
`patch -p1 --fuzz=0`. Rebuild the embedded JavaScript from the authored
sources with `python3 tools/build_archived_chess_family.py marseillais_chess`.

The board shows the active color and moves remaining, legal pieces and
destinations, check, the last move and the result. The balanced opening
gives White one move. Subsequent turns have two moves, and giving check
hands off immediately. The engine requires king safety after each move
and allows a first-move en passant capture against a pawn that advanced
two squares on either move of the previous turn. BuildPlay retains its
bare-kings and 400-move draws.
[John Beasley's endgame analysis](https://www.jsbeasley.co.uk/besn/s8.pdf#page=4) ·
[Mats Winther's rules](https://mats-winther.github.io/bg/marseillaischess.htm).

For v3, export `declarative_ui.ui_code` from
[pinned v2](https://buildplay.fun/games/857ae766-2e09-4ba5-86b9-2960adc43940/versions/2)
as `ui.js` with its original line endings. Apply
[the follow-up repair](marseillais-chess-v2-passive-artwork.patch) with
`patch -p1 --fuzz=0`. Piece and marker artwork is passive, so the game’s
declared legal squares and promotion choices handle all actions.

### Briscan v2

Export [pinned v1](https://buildplay.fun/games/257a6ef6-3158-44a8-87d9-c15af3dcd5c2/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui-instructions.txt` with a final LF. Use sorted two-space UTF-8 JSON and
preserve JavaScript line endings. Apply [briscan-v1.patch](briscan-v1.patch)
with `patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
Rebuild the [authoring package](../declarative/briscan.json) with
`python3 tools/build_archived_trick_games.py briscan`.

The table shows each player's running total with captured card points, the
current and previous tricks, and the final score. Legal cards and follow
requirements update when the stock runs out. A suit button stages a marriage
for the next lead. BuildPlay keeps its two-player, single-deal variant with
a 32-card pack, marriage declarations, end-of-deal bonuses, and a vole for
winning all sixteen tricks. The historical game plays to 600 points and
recognizes additional declarations.
[Académie des jeux oubliés](https://salondesjeux.fr/briscan.htm) ·
[David Parlett's Penguin Book of Card Games](https://rexresearch1.com/CardGamesLibrary/PenguinBookCardGames.pdf#page=379).

### Cram v2

Export [pinned v1](https://buildplay.fun/games/7a8ebfd1-f278-491b-bd24-03349614f459/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui-instructions.txt` with a final LF. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/65b9434/games/declarative/cram.json).
Use sorted two-space UTF-8 JSON with a final LF and preserve the JavaScript
line endings. Apply [cram-v1-player-repair.patch](cram-v1-player-repair.patch)
with `patch -p1 --fuzz=0`, then restore `ui.js` to `declarative_ui.ui_code`.
Regenerate the bundled reducer with `python3 tools/build_archived_abstract_games.py cram`.

The board distinguishes legal starts and finishes, draws each domino as one
piece, and highlights the last placement. It names the active player and
explains the result when no adjacent empty squares remain. BuildPlay uses
two players on a 6×6 board. Either player may place in either orientation,
and the last legal placement wins.
[University of Michigan rules](https://websites.umich.edu/hlm/math310/games1.pdf#page=2) ·
[Ball State research](https://openjournals.bsu.edu/mathexchange/article/download/6157/3341#page=3).

### Zwickern v2

Export [pinned v1](https://buildplay.fun/games/f2b1c524-b71a-4805-bda4-1917d639a9eb/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_logic_rules` as
`rules.txt` and `game_ui_rules` as `ui-instructions.txt`, each with a final LF.
Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/108b126/games/declarative/zwickern.json).
Use sorted two-space UTF-8 JSON with a final LF and preserve the JavaScript
line endings. Apply [zwickern-v1-player-repair.patch](zwickern-v1-player-repair.patch)
with `patch -p1 --fuzz=0`, then restore `ui.js` to `declarative_ui.ui_code`.
Rebuild the [authored table](../declarative/zwickern.json) with
`python3 tools/build_archived_pile_games.py zwickern`.

The board previews automatic captures, shows turn and stock, and reports
the last play and each player's score. A card clears the table whenever its
value can partition all remaining table cards into captures. BuildPlay
keeps its two-player, 52-card short game with fixed values, automatic captures,
and its existing score schedule.
[Schmidt Spiele, rule 211](https://www.schmidtspiele.de/files/Retail/300dpi_JPG/49195_300er_Spielesammlung_D.pdf#page=22) ·
[Pagat field rules and variants](https://www.pagat.com/fishing/zwicker.html).

### Triomphe v2

Export [pinned v1](https://buildplay.fun/games/aed43c68-2840-4831-a973-a2875e2e7973/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules` with a final LF. Use sorted two-space UTF-8 JSON and
preserve JavaScript line endings. Apply [triomphe-v1.patch](triomphe-v1.patch)
with `patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
Rebuild the reducer in the [authoring package](../declarative/triomphe.json)
with `python3 tools/build_archived_trick_games.py triomphe`.

The compact table names the active seat, explains stock swaps and legal
plays, and shows match points alongside tricks. The deciding trick remains
visible across the redeal. BuildPlay keeps its two-player French Ruff
variant with five tricks per hand, optional stock robbing, and seven points
to win. [Charles Cotton](https://books.google.com/books?id=FupmAAAAcAAJ) ·
[David Parlett](https://www.parlettgames.uk/histocs/euchre.html).

### Boston v2

Export [pinned v1](https://buildplay.fun/games/c82cdbb8-8116-4b29-ab7c-de4f23753882/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_logic_rules` as
`rules.txt` with a final LF. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/108b126/games/declarative/boston.json).
Use sorted two-space UTF-8 JSON and preserve the JavaScript line endings.
Apply [boston-v1.patch](boston-v1.patch) with `patch -p1 --fuzz=0`, then
restore `ui.js` to `declarative_ui.ui_code`. Rebuild the reducer in the
[authoring package](../declarative/boston.json) with
`python3 tools/build_archived_trick_games.py boston`.

The table offers compact bidding and trump controls, sorts the hand by suit,
shows legal cards, and retains the latest completed trick and its winner.
It identifies the soloist, tracks the contract and names the winning side.
BuildPlay keeps the four-player single deal, a single auction circuit from 5
to 13, and the first seat's five-trick contract if everyone passes.
[Foster’s Complete Hoyle](https://www.gutenberg.org/cache/epub/53881/pg53881-images.html#:~:text=OBJECTS%20OF%20THE%20GAME.%20In%20Boston) ·
[The American Hoyle](https://upload.wikimedia.org/wikipedia/commons/b/bc/The_American_Hoyle%2C_or%2C_Gentleman%27s_hand-book_of_games_%28Brisbane%2C_1864%29_%28americanhoyleorg00dick%29.pdf#page=195).

### Spirit Island: Jagged Earth v2

Export [pinned v1](https://buildplay.fun/games/06b77a61-919a-447e-9cf6-f8bc18f0b171/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export the stored authoring
examples and schemas as `unit-tests.json` and `game_ui_rules` as
`ui-instructions.txt`. Use LF endings, sorted two-space UTF-8 JSON and one
trailing newline per file. Apply
[spirit-island-jagged-earth-v1.patch](spirit-island-jagged-earth-v1.patch)
with `patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.

The compact board identifies the spirit in play, usable powers and legal lands.
It shows each land's counts, the last accepted action, and the outcome. The
server reports cooperative wins and losses and rejects a stray land field in
energy and end-turn moves.

BuildPlay keeps its simplified 2–4-player game with nine lands, four shared
powers, deterministic token effects and an automatic Invader phase. The
[publisher's expansion rulebook](https://meepletron-storage.s3.us-east-2.amazonaws.com/resources/spirit_island-jagged-earth-rulebook.pdf)
and [core rulebook](https://meepletron-storage.s3.us-east-2.amazonaws.com/resources/spirit_island-rulebook.pdf)
describe the tabletop game's distinct Spirit powers, token effects and
cooperative objective.

### Reversis v2

Export [pinned v1](https://buildplay.fun/games/6e3b767f-64f0-4eeb-b339-03788bad1898/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui_instructions.txt` with one final LF. Take `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/3f3260d/games/declarative/reversis.json).
Use sorted two-space UTF-8 JSON and preserve the JavaScript line endings.
Apply [reversis-v1.patch](reversis-v1.patch) with `patch -p1 --fuzz=0`,
then restore `ui.js` to `declarative_ui.ui_code`. Rebuild the reducer in the
[authoring package](../declarative/reversis.json) with
`python3 tools/build_archived_trick_games.py reversis`.

The dealer sees the remaining discards, and players see legal cards by suit,
the latest trick and its penalty, and the final result. BuildPlay keeps the
four-player, 48-card, single-deal variant with four dealer discards, no trumps,
lowest penalty scoring, and a win for taking all eleven tricks.
[L’Encyclopédie](https://fr.wikisource.org/wiki/L%E2%80%99Encyclop%C3%A9die/1re_%C3%A9dition/REVERSIS_le_jeu_du) ·
[David Parlett](https://www.parlettgames.uk/histocs/reversis.html).

### Bulls and Cows Letters v2

Export [pinned v1](https://buildplay.fun/games/88bf60d7-643b-4514-96d3-f74091db63d4/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, `rules.txt` from `game_logic_rules`, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON,
LF line endings, and a final LF. Apply
[bulls-and-cows-letters-v1.patch](bulls-and-cows-letters-v1.patch) with
`patch -p1 --fuzz=0`. The
[authoring package](../declarative/bulls_and_cows_letters.json) embeds the
reducer and the authoritative guess list with
`python3 tools/build_bulls_and_cows_letters.py`.

The board explains the two clue counts, validates guesses before submission,
and shows the newest public guesses first. Older clues are available during
the player's turn. BuildPlay keeps the shared four-letter English answer,
the existing word list, and ten guesses per player in a 2–4 player race.
[Dyalog's letter-code rules](https://dfns.dyalog.com/n_mmind.htm) ·
[Mark Huckvale's alternating-turn rules](https://markhuckvale.com/games/bulls/).

### MicroMacro: Crime City v2

Export [pinned v1](https://buildplay.fun/games/3cfb1d0a-f0d5-4458-ab62-7b9ed50bdf83/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui_instructions.txt`. Take `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/c020cce/games/declarative/micromacro.json).
Use sorted two-space UTF-8 JSON, LF endings, and a final LF. Apply
[micromacro-v1.patch](micromacro-v1.patch) with `patch -p1 --fuzz=0`
and restore `ui.js` to `declarative_ui.ui_code`. Regenerate the embedded
reducer in the [authoring package](../declarative/micromacro.json) with
`python3 tools/build_archived_investigations.py micromacro`.

Answers require coordinate confirmation. The grid identifies evidence,
marks locations that match known clues, and records the latest public
action. The board explains both ways a case can fail. BuildPlay's grid
variant has three questions, 20 searches, three strikes and rotating
turns for 2–4 investigators. See [Edition Spielwiese's tabletop rules](https://edition-spielwiese.de/en/spiel/micromacro-crime-city/).

For v3, export `ui.js`, `presentation.json` and `translations.json` in the
same format from [pinned v2](https://buildplay.fun/games/3cfb1d0a-f0d5-4458-ab62-7b9ed50bdf83/versions/2).
Apply [micromacro-v2.patch](micromacro-v2.patch) with `patch -p1 --fuzz=0`
for shorter localized counters and search feedback.

For v4, export `ui.js` from [pinned v3](https://buildplay.fun/games/3cfb1d0a-f0d5-4458-ab62-7b9ed50bdf83/versions/3)
and apply [micromacro-v3.patch](micromacro-v3.patch). The rendered pieces are
passive and the declared targets handle taps.

### Trappola v2

Export [pinned v1](https://buildplay.fun/games/4711a186-48ce-45bd-b975-bf6f8cb8e69d/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Take `unit_tests.json` from
the [v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/trappola.json).
Use sorted two-space UTF-8 JSON and retain the original JavaScript line endings.
Apply [trappola-v1.patch](trappola-v1.patch) with `patch -p1 --fuzz=0`, then
restore `ui.js` to `declarative_ui.ui_code`. Regenerate the embedded reducer in
the [authoring package](../declarative/trappola.json) with
`python3 tools/build_archived_trick_games.py trappola`.

The table highlights legal cards, explains the lead and follow-suit options,
and shows the most recent trick winner and deal score breakdown. Exchanged
cards are public for the rest of the deal. The last trick of deal one stays
visible when the second deal starts. The BuildPlay variant uses a 36-card
pack with French suits, two deals, no trumps, and automatic combinations.
[Pagat](https://www.pagat.com/trappola/) ·
[Shire Games two-player rules](https://www.knauer.org/mike/sca/classes/trappola.html) ·
[International Playing-Card Society historical research](https://www.i-p-c-s.org/wp/wp-content/uploads/2024/08/Trappola-English.pdf).

### Chowka Bhara v2

Export [pinned v1](https://buildplay.fun/games/0cb6f4aa-a23a-40d8-9953-1b86451380de/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Take `unit_tests.json` from
the [v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/chowka_bhara.json).
Save `game_ui_rules` as `ui_instructions.txt`. Use sorted two-space UTF-8 JSON,
LF endings, and a final LF. Apply [chowka-bhara-v1.patch](chowka-bhara-v1.patch)
with `patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
Regenerate the embedded reducer in the [source package](../declarative/chowka_bhara.json)
with `python3 tools/build_archived_circuit_games.py chowka_bhara`.

Numbered pawns support touch selection and drag, with separate reserves and
home slots. The board shows the active seat, last move, extra throw and
final home counts. A blocked 4 retains its extra throw. BuildPlay keeps the
two-player 32-square circuit, automatic throws of 1–4, four safe corners,
exact finishes and a 300-throw limit. The documented traditional 5×5 game
uses a different route and cowrie scoring.
[Roll the Dice rules](https://rollthedice.in/pages/how-to-play-chowka-bara-5-house) ·
[Vidyaranya Kannada Kuta tournament rules](https://www.vidyaranyakannadakuta.org/downloads/2013/olympiadrules/Chowka_Bhara_Rules.pdf).

### Gettysburg v2

Export [pinned v1](https://buildplay.fun/games/eafd0454-21a9-4854-b7bc-e09217713e23/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, `ui_instructions.txt` from `game_ui_rules`, and
`all_state_public.json`. Use sorted two-space UTF-8 JSON, LF endings, and one
final LF. Apply [gettysburg-v1.patch](gettysburg-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code` in the
[authoring package](../declarative/gettysburg.json). Regenerate the package
with `python3 tools/build_gettysburg.py`.

Players select units and legal destinations directly on the 4×5 board.
Markers preview combat and the board shows the active army, remaining
strength, last action, and result. The public-state flag removes the privacy
handoff in pass-and-play. BuildPlay uses deterministic strength comparisons,
elimination or a 30-action limit, and draws for tied strength.
[Avalon Hill's edition history](https://www.vftt.co.uk/files/AH%20The%20General/The%20General%20Vol%2001%20No%202.pdf#page=1)
· [Gettysburg ’88 rules clarifications](https://tesera.ru/images/items/332259/Illustrated_Optional_Rules_and_Clarifications_for_Gettysburg.pdf).

### Hive v4

Export [pinned v3](https://buildplay.fun/games/cfe8dfd4-bf49-4317-9a91-9b95d0435d6b/versions/3)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `unit_tests.json`
from the v3 authoring package. Use sorted two-space UTF-8 JSON and LF line
endings. Apply [hive-v3.patch](hive-v3.patch) with `patch -p1 --fuzz=0`
and restore `ui.js` to `declarative_ui.ui_code`.

The board fits the hive and marks legal pieces, destinations, stack height,
and surrounded Queens. Ground slides must keep a shared edge with the hive
through the move. The terminal example uses a connected starting hive and
a legal slide. BuildPlay keeps the base set, first-turn Queen option,
elevated Beetle gate exemption, and 300-ply draw.
[Gen42 rules](https://www.gen42.com/wp-content/uploads/Hive-rules.pdf) ·
[World Hive Tournaments rules FAQ](https://www.worldhivetournaments.com/rules-of-hive/).

### Tamerlane Chess v2

Export [pinned v1](https://buildplay.fun/games/bc805485-6975-45d1-bd3f-b29dabfd6639/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use sorted two-space UTF-8
JSON, LF endings, and one final LF. Apply
[tamerlane-chess-v1.patch](tamerlane-chess-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code` in the
[authoring package](../declarative/tamerlane_chess.json).

The board distinguishes the active seat, legal sources and destinations,
and explains the last capture, promotion, Shah swap or pawn redeployment.
BuildPlay uses the 11×10 board with two citadels, fork-only initial
redeployment of the pawn of pawns, a Shah swap with an officer, immediate
enemy-citadel draws, and automatic repetition and quiet-move draws.
[Tamerlane Chess Club rules via ChessBase](https://en.chessbase.com/post/tamerlane-chess-revived) ·
[TerraPrint rules](https://terraprint.co/chess_rules/tamerlane.html).

### Terrace v3

Export `declarative_ui.ui_code` from
[pinned v2](https://buildplay.fun/games/5359c204-ad97-479a-a009-9b6951772685/versions/2)
as `ui.js` with LF endings and a final LF. Apply
[terrace-v2.patch](terrace-v2.patch) with `patch -p1 --fuzz=0`.
Tap a selected piece again to clear the board's selection and legal highlights
together.

### Terrace v2

Export [pinned v1](https://buildplay.fun/games/5359c204-ad97-479a-a009-9b6951772685/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_ui_rules` as
`ui_instructions.txt`. Take `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/0529145/games/declarative/terrace.json).
Use sorted two-space UTF-8 JSON, LF endings, and a final LF. Apply
[terrace-v1.patch](terrace-v1.patch) with `patch -p1 --fuzz=0` and restore
`ui.js` to `declarative_ui.ui_code`. The
[authoring package](../declarative/terrace.json) embeds its reducer with
`python3 tools/build_archived_chess_family.py terrace`.

The board marks movable pieces, empty landings, downhill captures, and each
T's destination. The public last-move record supports board feedback and
replay. The game retains the two-player 8×8 setup, own-piece captures, and
400-move draw. [Terrace rules overview](https://playterrace.com/) ·
[Original publisher's description](https://pied.nu/dragon/files/Drmg192.pdf#page=103).

### Embassy chess v2

Export [pinned v1](https://buildplay.fun/games/d3dc9e42-9d48-4142-89ea-3ea2b54ea6c2/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use sorted two-space
UTF-8 JSON, LF endings and a final LF. Apply
[embassy-chess-v1.patch](embassy-chess-v1.patch) with `patch -p1 --fuzz=0`
and restore `ui.js` to `declarative_ui.ui_code`. The
[authoring package](../declarative/embassy_chess.json) embeds the reducer
with `python3 tools/build_archived_chess_family.py embassy_chess`.

The board marks playable pieces and legal destinations, names promotions,
and shows the active color, check, the last move and the result. Castling
highlights both pieces, and en passant uses the capture marker. The draw
offer control starts on Black's first turn, when an offer can reach a player
eligible to accept it. The game follows Kevin Hill's 10×8 setup, with a marshal
on f, a cardinal on g, three-square castling and six promotion choices.
[BrainKing variant rules](https://brainking.com/en/GameRules?tp=41) ·
[EvoChess variant rules](https://www.evochess.com/chess-variant/embassy) ·
[FIDE Laws of Chess](https://handbook.fide.com/chapter/E012023).

### Tiến lên v2

Export [pinned v1](https://buildplay.fun/games/a6388ef7-b498-48f7-bbef-bbdf6112f2ed/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_ui_rules` as
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON, LF endings and a final LF.
Apply [tien-len-v1.patch](tien-len-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/tien_len.json) embeds the reducer with
`python3 tools/build_archived_shedding.py tien_len`.

The compact table shows the active seat, passes, the top play and all four
places. The hand highlights legal continuations, and the buttons show when
the selection can be played or passed. Computer players compare all possible
highest suits for sequences and rank bombs by the published strength order.
BuildPlay keeps its four-player Southern-style variant with a mandatory 3♠
opening, bomb re-entry after passing, and play through third place.
[Pagat rules](https://www.pagat.com/climbing/thirteen.html) ·
[play.cards rules](https://play.cards/rules/tienlen).

### Capablanca Chess v3

Export `declarative_ui.ui_code` from
[pinned v2](https://buildplay.fun/games/e8e83274-9903-4669-814f-9a336df0d478/versions/2)
as `ui.js` with LF endings and a final LF. Apply
[capablanca-chess-v2.patch](capablanca-chess-v2.patch) with `patch -p1 --fuzz=0`.
Keep pieces and board markers display-only so the host exposes only legal
square targets and the promotion controls.

### Capablanca Chess v2

Export [pinned v1](https://buildplay.fun/games/e8e83274-9903-4669-814f-9a336df0d478/versions/1)
as `ui.js`, `server.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_logic_rules`
as `rules.txt` and `game_ui_rules` as `ui_instructions.txt`. Take
`unit_tests.json` from the v1 authoring package in commit `5c8ac55`. Use
sorted two-space UTF-8 JSON, LF endings, and a final LF. Apply
[capablanca-chess-v1.patch](capablanca-chess-v1.patch) with
`patch -p1 --fuzz=0`. The [authoring package](../declarative/capablanca_chess.json)
uses `python3 tools/build_archived_chess_family.py capablanca_chess` to embed
the rules and reducer.

The board marks playable pieces, distinguishes captures from empty
destinations, names promotion choices, and shows whose turn it is, the
checked king, the last move and how the game ended. The rules now recognize
common insufficient-material draws. BuildPlay retains the 10×8 opening
with the archbishop on c and chancellor on h, three-square castling, six
promotion choices and its 300-half-move limit.
[PyChess Capablanca rules](https://www.pychess.org/variants/capablanca) ·
[Triple S Games rules](https://www.thegamecrafter.com/games/10x8-chess-board) ·
[FIDE Laws of Chess](https://handbook.fide.com/chapter/e012023).

### Baccarat v2

Export [pinned v1](https://buildplay.fun/games/1e67074e-5219-45f3-9c6c-d9da1df4fd88/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui_instructions.txt` from `game_ui_rules`. Use sorted
two-space UTF-8 JSON, LF endings, and a final LF. Apply
[baccarat-v1.patch](baccarat-v1.patch) with `patch -p1 --fuzz=0` and restore
`ui.js` to `declarative_ui.ui_code`. The [authoring package](../declarative/baccarat.json)
uses `python3 tools/build_archived_card_tables.py baccarat` to embed the reducer.

The compact table highlights the active bettor and keeps only the bet buttons
actionable. It records the two bets
and shows each hand’s total and third-card decision. The result names the hand
that won the deal and shows which bets matched it, including shared wins and pushes.
BuildPlay uses the [Punto Banco drawing table](https://www.gra.gov.sg/docs/default-source/game-rules/mbs/baccarat-games/mbs-baccarat-game-rules-ver-7.pdf)
with a fresh single deck, two sequential bettors, and one deal with shared-pot settlement.

### Ashtapada v2

Export [pinned v1](https://buildplay.fun/games/1f47440e-992e-44e4-8d0f-19298a13a3cc/versions/1)
as `ui.js`, `server.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Use sorted two-space UTF-8 JSON, LF line endings, and a
final LF. Apply [ashtapada-v1.patch](ashtapada-v1.patch) with
`patch -p1 --fuzz=0`. The complete authoring package is
[ashtapada.json](../declarative/ashtapada.json).

The board marks legal pawns and the selected destination, shows the throw and
active player, and separates reserve pawns from finished pawns. A blocked
throw of 4 retains the turn, consistent with the published extra-throw rule.

The [Digital Ludeme Project](https://ludii.games/details.php?keyword=Ashtapada)
records partial historical rules. The [A4 Games reconstruction](https://a4gamescompany.wordpress.com/wp-content/uploads/2018/05/ashtapada-10-2mb-pdf.pdf)
uses a spiral and cowries. BuildPlay uses its published 64-step circuit,
one four-valued throw, four pawns per side, and a 300-throw limit.

### Shatra v3

Export [pinned v2](https://buildplay.fun/games/166ba90a-e4c8-42b4-b3fa-84305a687b98/versions/2)
as `ui.js`, `server.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use sorted two-space UTF-8
JSON, LF line endings, and a final LF. Apply [shatra-v2.patch](shatra-v2.patch)
with `patch -p1 --fuzz=0`. The complete authoring package is
[shatra.json](../declarative/shatra.json).

The board identifies the side continuing a capture, keeps switchable pieces
marked, and offers explicit promotion choices when a shatra can promote in
place. The winner's color identifies the result after blockade. Sideways
shatra moves count toward the existing repetition and reversible-turn draws.

BuildPlay uses the 62-square Altai board, reserve deployment, longest jump
chains, and a Biy capture or blockade win. It retains its published officer
set and allows sideways returns, a difference from the sporting code.
[Turan Games](https://turangames.org/sports/shatra) summarizes the board
and capture rules. [Zvezda Altaya](https://zvezdaaltaya.ru/2013/11/chto-takoe-altaj-shatra/)
documents the history and the sporting code's restriction on immediate
sideways returns.

### Auction Bridge v2

Export [pinned v1](https://buildplay.fun/games/f4336532-0f09-446e-80b6-6a2dbca66b34/versions/1)
as `ui.js`, `presentation.json` with the remaining portable UI fields,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Use sorted two-space UTF-8 JSON and a final LF.
Apply [auction-bridge-v1.patch](auction-bridge-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.

The bidding table keeps the hand above the bids and displays suit values.
During play, the table names the player controlling dummy, shows the lead
and last trick winner, and displays the contract target. The score separates
games won, progress toward the next game, and total points. The result
identifies the points winner or draw alongside the rubber bonus.

BuildPlay uses the [1908 Portland and Bath Auction Bridge laws](https://en.wikisource.org/wiki/Hoyle%27s_Games_Modernized/Auction_Bridge)
and their [inherited Bridge scoring](https://en.wikisource.org/wiki/Hoyle%27s_Games_Modernized/Bridge),
including a mandatory dealer opening, value-based overcalls, full odd-trick
scoring on a made contract, and a 250-point rubber bonus.

### Tichu v5

Export `server_code` from [pinned v4](https://buildplay.fun/games/b920cb91-0d2f-4952-a7d9-48e17ccd5e6c/versions/4)
as `server.js` and apply [the shuffle repair](tichu-v4-shuffle.patch) with
`patch -p1 --fuzz=0`. The opening deal uses the match random stream.

### Tichu v4

Export [pinned v3](https://buildplay.fun/games/b920cb91-0d2f-4952-a7d9-48e17ccd5e6c/versions/3)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`. Export
`translations.json` without synthesized English and `ui_instructions.txt`
from the published instructions. Take `unit_tests.json` from the v3
authoring package. Use sorted two-space UTF-8 JSON, LF line endings, and a
final LF. Apply [tichu-v3.patch](tichu-v3.patch) with `patch -p1 --fuzz=0`.

The table groups partners, marks the active seat and legal card choices, and
shows the top combination, recent trick actions, and final partnership
scores. The rules allow every physical card selection for legal combinations,
compare straight-flush bombs by length before rank, and restrict the Phoenix
to ranks 2 through Ace inside combinations. The existing illustrated examples
reflect the updated views and terminal outcome.

BuildPlay uses one four-player partnership deal, scheduled calls before the
exchange, a mandatory Mah Jong opening card, and in-turn bombs. It retains
its published single-deal scoring and automatic Dragon gift on the last
play. [Fata Morgana](https://fatamorgana.ch/fatamorgana/tichu/english-rules)
and [Rio Grande Games](https://www.riograndegames.com/wp-content/uploads/2013/02/Tichu-Rules.pdf)
document the tabletop game with wishes, out-of-turn bombs and a 1,000-point
match.

### Acey-Deucey v2

Export [pinned v1](https://buildplay.fun/games/aff5669e-5e38-49f4-b59f-208f1c74034f/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export the published instructions as `ui_instructions.txt` and the translations
without synthesized English as `translations.json`. Take `unit_tests.json`
from the v1 authoring package. Use sorted two-space UTF-8 JSON, LF line
endings, and one final LF per file. Apply [acey-deucey-v1.patch](acey-deucey-v1.patch)
with `patch -p1 --fuzz=0`. Rebuild the checked-in presentation with
`python3 tools/build_archived_race_games.py acey_deucey`.

[Backgammon Galore's American rules](https://www.bkgm.com/variants/AceyDeucey-American.html)
document off-board entry, the 1–2 bonus, bar priority, and bearing off.
BuildPlay retains its automatic turn rolls and 240-step draw. The board
explains each phase, marks playable sources and destinations, and retains the
last checker move and hit for both players and replay.

### Trex v3

Export [pinned v2](https://buildplay.fun/games/77524a32-8381-4b28-9500-43a4d28d763c/versions/2)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`. Use
the stored authoring package for `unit_tests.json`, `tutorial.json`,
`translations.json` without synthesized English, `rules.txt`, and
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and LF line endings
with one final LF per file. Apply [trex-v2.patch](trex-v2.patch) with
`patch -p1 --fuzz=0`. Restore the changed fields in the versioned package
and let the server generate the compatibility client from the UI.

BuildPlay rotates the chooser across five deals and uses reversed scoring
with the lowest total winning. [Jawaker](https://blog.jawaker.com/en/trix-rules-en/)
documents the five contracts and the traditional four-kingdom format.
[Pagat](https://www.pagat.com/compendium/trex.html) documents reversed
scoring, unrestricted heart leads, and play without doubling.

The table shows each contract's scoring, legal cards, the current suit and
Trex runs, and the latest result. A forced pass skips seats that have already
emptied their hands. Final totals carry an explicit win or draw outcome.

### Ard Ri v2

Export [pinned v1](https://buildplay.fun/games/00e49502-f229-494d-85a6-14f4680a3f8e/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export translations without synthesized English as `translations.json`,
the stored examples and schemas as `unit_tests.json`, and the published
instructions as `ui_instructions.txt`. Use sorted two-space UTF-8 JSON,
LF line endings and one final LF per file. Apply
[ard-ri-v1.patch](ard-ri-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/ard_ri.json) with
`python3 tools/build_archived_tafl_games.py ard_ri`.

BuildPlay uses 16 attackers against eight defenders and their king, rook-like
slides, corner escape, and capture of the surrounded king, with the board edge
counting as one blocked side. [Chess & Tafl](https://afrochess.co.za/hnefatafl/ard-ri/rules/)
documents a one-step corner-escape reconstruction with the same opening.
The [World Tafl Federation](https://aagenielsen.dk/TaflRulesEnglish.pdf#page=1)
documents a throneless edge-escape edition.

The board shows eligible pieces and their destinations, last move and captures,
and the reason play ended. A side out of legal moves loses even on move 160.

### Risk Legacy v2

Export [pinned v1](https://buildplay.fun/games/9aedcd07-873f-486d-b9f6-0f582645eb46/versions/1)
as `server.js`, `ui.js` and `presentation.json` without `ui_code`. Export the
stored examples and schemas as `unit_tests.json`, the translations without
synthesized English as `translations.json`, and the interface instructions as
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON, LF line endings and one
final LF per file. Apply [risk-legacy-v1.patch](risk-legacy-v1.patch) with
`patch -p1 --fuzz=0`. Restore `ui.js` as `declarative_ui.ui_code` in the merged
package.

BuildPlay uses a standalone 12-territory game for three or four players.
Combat compares committed armies with defending armies, factions have fixed
bonuses, and conquest or the 90-action limit decides the match.
[Hasbro's rulebook](https://www.hasbro.com/common/documents/60D52426B94D40B98A9E78EE4DD8BF94/CF415FFE3B8E456B9602F42E3BA24684.pdf)
describes the tabletop campaign, dice combat and Red Star victory condition.

The compact graph shows the active seat, legal routes, the last action, each
faction's totals and the reason the match ended. An adjacent friendly stack
acts as a destination when another stack is selected for fortification. The
rules record accepted actions for replay and return the public match outcome
independently of token payouts.

### Hanamikoji v4

Export [pinned v3](https://buildplay.fun/games/e7d619e6-42fa-4822-b237-fb379a74301e/versions/3)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use sorted two-space UTF-8
JSON and one final LF per file. Apply
[hanamikoji-portal-v3.patch](hanamikoji-portal-v3.patch) with `patch -p1 --fuzz=0`.
Restore `ui.js` as `declarative_ui.ui_code` in the merged package.

This record uses seat one to open, gives the next opening to the seat with
fewer charm points (alternating on ties), and caps the match at 20 rounds.
The four actions, persistent favor and victory thresholds come from
[EmperorS4's Hanamikoji](https://en.emperors4.com/game/hanamikoji).
The compact table shows gift counts by seat and item, favor holders, legal
hand selections, pair membership and the final scoring reason. The rules
reject malformed two-pair submissions through the normal invalid-move path.

### Ristikontra v2 and v3

Export [pinned v1](https://buildplay.fun/games/24c6d58d-22e0-40dd-80b1-4cefd958a872/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export the translations without synthesized English as `translations.json`,
the stored examples and schemas as `unit_tests.json`, and the published rules
and instructions as `rules.txt` and `ui_instructions.txt`. Use sorted two-space
UTF-8 JSON and a final LF per file. Apply
[ristikontra-v1.patch](ristikontra-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/ristikontra.json) with
`python3 tools/build_archived_trick_games.py ristikontra`.

BuildPlay uses one four-player deal with fixed partnerships. The team with
more card points wins and 60–60 draws. [Pagat](https://www.pagat.com/sedma/ristikontra.html)
documents the traditional matching-rank tricks, blind stock play,
consecutive-lead rule, and multi-deal scoring. The compact table shows each
partnership's score, the lead rank, the last trick's points, and the winning
team. The rules engine retains the completed trick for the table and replay.

For v3, export the reducer from
[pinned v2](https://buildplay.fun/games/24c6d58d-22e0-40dd-80b1-4cefd958a872/versions/2)
as `ui.js` and apply [ristikontra-v2.patch](ristikontra-v2.patch) with
`patch -p1 --fuzz=0`. Legal hand cards declare their own tap action, and
played cards and highlights are passive.

### War (Flip Duel) v2

Export the [pinned v1](https://buildplay.fun/games/03da8e97-eadc-4e72-8f6c-2a2d4f70b184/versions/1)
reducer as `ui.js`, the remaining declarative fields as `presentation.json`,
and the translations without synthesized English as `translations.json`.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[war-flip-duel-v1.patch](war-flip-duel-v1.patch) with `patch -p1 --fuzz=0`.
The [War (Flip Duel) package](../declarative/war_flip_duel.json) holds the
dedicated table.

The compact table aligns each player and deck count with their revealed card.
It shows when flipping is available, who took the pile, whether a war is
underway, and when the 300-flip limit decided the result. BuildPlay uses
sequential flips and up to three face-down cards per player in a war, reserving
a card to reveal when possible. [Bicycle](https://bicyclecards.com/how-to-play/war/)
documents the base game, and [Pagat](https://www.pagat.com/war/war.html)
documents different procedures for short decks.

### Battle Dice v2

Export [pinned v1](https://buildplay.fun/games/1a233bfb-9141-4fa4-a032-f13a29df87a1/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt`,
`ui_instructions.txt`, and `unit_tests.json` from the v1 authoring package.
Use sorted two-space UTF-8 JSON and LF line endings with one final LF per
file. Apply [battle-dice-v1.patch](battle-dice-v1.patch) using
`patch -p1 --fuzz=0`. The updated authoring package is
[battle_dice.json](../declarative/battle_dice.json).

BuildPlay uses a two- or three-player dice duel with three six-sided dice.
Players may reroll their lowest die once. Triples outrank pairs, pairs
compare the matched face then the spare die, and unmatched hands compare
totals. A tied round gives no point. Three round points win immediately,
and top scorers share the win after the ninth round. The
[Oaklands dice guide](https://oaklandsinfants.org/wp-content/uploads/2020/05/Dice-Games.pdf#page=2)
describes the related high-total game. The
[Playmates rulebook](https://www.marvelbattledice.com/pictures/MBDRules.pdf)
covers the licensed collectible figure game with the same title.

The table groups each player's dice with their score, names the active
seat, marks the reroll target, and keeps round results and last-action
feedback visible. Computer players keep triples. The match records each
top scorer's seat in a shared win.

### The Duke v3

Export [pinned v2](https://buildplay.fun/games/6052458c-a65d-4c1b-973e-e78185875373/versions/2)
as `server.js` and `ui.js` from the rules and reducer,
`presentation.json` from the other declarative fields, `translations.json`
without synthesized English, and `rules.txt` and `ui_instructions.txt` from
the game rules and instructions. Use sorted two-space UTF-8 JSON, LF line
endings and one final LF per file. Apply [the-duke-v2.patch](the-duke-v2.patch)
with `patch -p1 --fuzz=0`.

BuildPlay uses a fixed 6×6 opening, an eight-tile public reinforcement queue,
simplified two-sided moves, and a loss on blockage or Duke capture. At the
300-ply limit an unresolved game draws. The [Catalyst Game Labs rulebook](https://gamers-hq.de/media/pdf/18/13/e1/The-Duke-Rulebook-Lo-Res_FINAL.pdf#page=3)
documents the tabletop game’s selectable opening, random troop bag and
Duke-safety rules.

The board identifies the active seat, playable sources, legal destinations
and both tile faces. The reserve has its own selection step. Recent board
snapshots show the last move, capture or recruitment, including in replay.
Terminal results identify the winner or draw even in games with no tokens.
The localized rules name the General in the existing reinforcement queue.

### Adugo v2

Export [pinned v1](https://buildplay.fun/games/6de59849-e102-4c56-ba46-cdd55ffe08c8/versions/1)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from the rest
of `declarative_ui`, `translations.json` without synthesized English, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON
and one final LF per file. Apply [adugo-v1.patch](adugo-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the [authoring package](../declarative/adugo.json)
with `python3 tools/build_archived_abstract_games.py adugo`.

The board centers taps on the intersections, identifies whose turn it is,
marks capture jumps with ×, and shows the last move and the ending reason.
The [UFMG mathematics museum](https://www.mat.ufmg.br/museu/wp-content/uploads/2021/12/Jogos_de_Tabuleiro.pdf#page=27)
describes the five-capture and trapping goals. [UC Berkeley GamesCrafters](https://gamescrafters.berkeley.edu/games.php?game=adugo)
describes optional capture chains in its six-capture edition. BuildPlay
keeps its dogs-first, five-capture variant and the existing draw conditions.

### Fidchell v2

Export [pinned v1](https://buildplay.fun/games/a5e2c628-5ab1-4847-ad62-d421b29b8e31/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `unit-tests.json` from the
stored authoring examples and schemas, and `ui-instructions.txt` from
`game_ui_rules`. Use LF endings, sorted two-space UTF-8 JSON, and one
trailing newline per file. Apply [fidchell-v1.patch](fidchell-v1.patch)
with `patch -p1 --fuzz=0`. Regenerate the authored presentation with
`python3 tools/build_archived_tafl_games.py fidchell`.

BuildPlay uses a 7×7 tafl reconstruction with 12 attackers, six guards,
corner escape, four-sided king capture, and a 160-move limit. The
[World Tafl Federation Brandubh rules](https://aagenielsen.dk/brandubh2_rules_en.pdf)
document the related sliding, sandwich, escape, and blockade rules.
The [LUDOS rulebook](https://c.tabletopia.com/games/ludos-europe/rules/brandubh-rules/en)
also allows the board edge to help capture the king. The repair centers
destination hit areas, marks playable pieces, and shows the active side,
last slide, captures, and result. Corner escapes resolve sandwich captures,
and a blockade on move 160 takes precedence over the move-limit draw.

### Don't Break the Ice v3

Export [pinned v2](https://buildplay.fun/games/e2ccf176-c966-4d58-8aa4-fc84fec3ed46/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `tutorial.json` from the version's tutorial
and `unit_tests.json` from its stored authoring package. Normalize line
endings to LF and write sorted two-space UTF-8 JSON. End each file with one
LF. Apply [dont-break-the-ice-v2.patch](dont-break-the-ice-v2.patch) with
`patch -p1 --fuzz=0`.

This 7×7, two- to four-seat adaptation ends after the first player drops the
polar bear. Blocks survive along an unbroken row or column, and all other
seats win when the bear falls. Hasbro's [polar-bear edition](https://instructions.hasbro.com/en-us/instruction/do-not-break-the-ice-game)
and [C2093 rulebook](https://assets-us-01.kc-usercontent.com/500e0a65-283d-00ef-33b2-7f1f20488fe2/59cef288-b626-4a04-b154-357bfa47e89a/C20930920_Dont_Break_the_Ice_17_INST_FAR.pdf#page=4)
document the one-block turn and the falling figure. The repair makes the
visible ice directly tappable, names the active player, marks the last tap
and falling blocks, and reports the shared win in the match outcome.

### Smugglers’ Tide v2

Export [pinned v1](https://buildplay.fun/games/2638335a-1a83-435b-89c1-0fd064ab75fb/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Take `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/smugglers_tide.json).
Write sorted two-space UTF-8 JSON and end files with LF. Apply
[smugglers-tide-v1.patch](smugglers-tide-v1.patch) with `patch -p1 --fuzz=0`.
Rebuild the [authoring package](../declarative/smugglers_tide.json) with
`python3 tools/build_archived_race_adventures.py --game smugglers_tide`.

The board shows the current player, numbered route, legal stacks and
destinations, cards drawn, and the result. The last action remains visible
through the turn handoff and in history. BuildPlay keeps its hidden hands,
one to three actions per turn, forced pass when no move is available, and
smugglers who remain aboard once they reach the boat.
[Rio Grande Games’ Cartagena rules](https://www.riograndegames.com/wp-content/uploads/2017/04/Cartagena-2nd-Rules.pdf#page=2)

### Atomic Chess

- **Atomic Chess v2.** Export [version 1](https://buildplay.fun/games/e5549d5d-ab7a-4f31-aed4-3396c1bea2de/versions/1) as `ui.js`.
  Apply [atomic-chess-v1-player-repair.patch](atomic-chess-v1-player-repair.patch). Center the source and destination tap areas on the visible squares.
- **Atomic Chess v3.** Export the server code from
  [pinned v2](https://buildplay.fun/games/e5549d5d-ab7a-4f31-aed4-3396c1bea2de/versions/2)
  as `server.js` and apply [atomic-chess-v2-bot.patch](atomic-chess-v2-bot.patch).
  The computer evaluates legal capture replies and avoids immediate losses
  when a safer move is available.
- **Atomic Chess v4.** Export `server_code` as `server.js` and
  `declarative_ui.ui_code` as `ui.js` from
  [pinned v3](https://buildplay.fun/games/e5549d5d-ab7a-4f31-aed4-3396c1bea2de/versions/3).
  Apply [atomic-chess-v3.patch](atomic-chess-v3.patch) and take the remaining
  presentation, rules, translations and example fields from
  [the Atomic Chess package](../declarative/atomic_chess.json).
  Adjacent kings suppress direct check, a winning blast can answer check,
  and an exploded rook loses its castling right. The board shows legal taps
  and drops, the current side, the last blast and the result. The 300-half-move
  limit remains part of the BuildPlay variant.
  [Lichess Atomic rules](https://lichess.org/variant/atomic)
- **Atomic Chess v5.** Export `declarative_ui.ui_code` from
  [pinned v4](https://buildplay.fun/games/e5549d5d-ab7a-4f31-aed4-3396c1bea2de/versions/4)
  as `ui.js` and apply [atomic-chess-v4.patch](atomic-chess-v4.patch).
  Keep drop zones available for grabs from any legal piece and show outlines
  only for the selected piece's destinations.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Bester Bube v2

Export [pinned v1](https://buildplay.fun/games/97697359-6eff-4506-b724-b196eea693eb/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Take `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/b3c88d03f2d8e361635e5edff64e47b1670dedd6/games/declarative/bester_bube.json).
Use sorted two-space UTF-8 JSON and one trailing LF per file. Apply
[bester-bube-v1.patch](bester-bube-v1.patch) with `patch -p1 --fuzz=0`.
Rebuild the [game package](../declarative/bester_bube.json) with
`python3 tools/build_archived_trick_games.py bester_bube`.

BuildPlay keeps the compulsory five-trick deal for 3–5 players, with
follow-suit and compulsory trumping. [Parlett's account](https://www.rexresearch1.com/CardGamesLibrary/PenguinBookCardGames.pdf#page=168)
documents the 32-card pack, five-card hands and the two highest trumps.
The table makes each legal card tappable, identifies the current requirement
and keeps the last completed trick in the public view. New matches use the
platform's seeded shuffle.

### Boggle

- **Boggle v6.** Export [version 5](https://buildplay.fun/games/7ef83fe8-54d9-4e5b-aedc-3a22ea3a7bae/versions/5) as `server.js`, `ui.js`.
  Apply [boggle-v5-player-repair.patch](boggle-v5-player-repair.patch). Accept verified dictionary entries in both validation lists.
- **Boggle v7.** Export `server_code` from [pinned v6](https://buildplay.fun/games/7ef83fe8-54d9-4e5b-aedc-3a22ea3a7bae/versions/6) as `server.js`.
  Apply [the letter-grid repair](boggle-v6-shuffle.patch) with `patch -p1 --fuzz=0`. The match random stream selects and shuffles the letters.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Dawson's Chess, Chess960

- **Dawson's Chess v4.** Export [version 3](https://buildplay.fun/games/0fd38a18-64d0-4c90-8ab7-9d46c709332f/versions/3) as `ui.js` and apply [dawsons-chess-v3.patch](dawsons-chess-v3.patch). A second tap on the selected pawn also clears the Portal's selection.
- **Dawson's Chess v3.** Export [version 2](https://buildplay.fun/games/0fd38a18-64d0-4c90-8ab7-9d46c709332f/versions/2) as `server.js`, `ui.js`, `presentation.json` without `ui_code`, `translations.json` without synthesized English, and `ui_instructions.txt` from `game_ui_rules`. Take `unit_tests.json` from the [previous authoring package](https://github.com/yoav-zibin/course/blob/7a1a04586c3287dbf121285d36602981d606a75a/games/declarative/dawsons_chess.json). Apply [dawsons-chess-v2.patch](dawsons-chess-v2.patch) with `patch -p1 --fuzz=0`. Rebuild the [game package](../declarative/dawsons_chess.json) with `python3 tools/build_archived_abstract_games.py dawsons_chess`.
  The board marks compulsory captures and shows each side's turn, the latest move, and the winner when the other side is blocked. Stable pawn IDs support drag, capture feedback, and replay. The game keeps the eight-file, last-move-wins variant documented in [Thomas S. Ferguson's note](https://www.math.ucla.edu/~tom/papers/unpublished/DawsonChess.pdf#page=1).
- **Dawson's Chess v2.** Export [version 1](https://buildplay.fun/games/0fd38a18-64d0-4c90-8ab7-9d46c709332f/versions/1) as `ui.js`.
  Apply [dawsons-chess-v1-player-repair.patch](dawsons-chess-v1-player-repair.patch). Align the tap targets with the visible pawn squares.
- **Chess960 v3.** Export [version 2](https://buildplay.fun/games/d79ef4ac-ee55-4e88-98fe-bcfb4a59efae/versions/2) as `ui.js`.
  Apply [chess960-v2-player-repair.patch](chess960-v2-player-repair.patch). Align source and destination tap targets with the visible squares.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Straight Face Studio v3

Export [pinned v2](https://buildplay.fun/games/197b2b06-b321-47d0-b24b-137ffe276f4e/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Take `unit_tests.json` from the v2 authoring package.
Write sorted two-space UTF-8 JSON and end each file with one LF. Apply
[straight-face-studio-v2.patch](straight-face-studio-v2.patch) with
`patch -p1 --fuzz=0`. The complete generated package is
[straight_face_studio.json](../declarative/straight_face_studio.json).

The game keeps its three- or four-player symbol-prompt variant with a rotating
judge, two points for the chosen entry, and 24 actions. The
[PlayMonster rulebook](https://www.playmonster.com/wp-content/uploads/2019/05/UtterFamily_RULES-2.pdf#page=1)
describes the judging mechanic that inspired the variant. The repair names the
writer and judge, shows entry progress, labels submit and judging choices,
reports round awards and final scores, and rejects invisible-only entries.

### Pong Hau K'i v2

Export [pinned v1](https://buildplay.fun/games/26a5518f-f1b9-48fb-ac0c-4c68015ce51e/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `ui_instructions.txt`
from `game_ui_rules` and `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/7a06e286ef114b412cd8318fda442fbd981bfb5d/games/declarative/pong_hau_ki.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[pong-hau-ki-v1.patch](pong-hau-ki-v1.patch) with `patch -p1 --fuzz=0`.
Rebuild the presentation in [pong_hau_ki.json](../declarative/pong_hau_ki.json)
with `python3 tools/build_archived_abstract_games.py pong_hau_ki`.

UC Berkeley's [GamesCrafters rules](https://gamescrafters.berkeley.edu/games.php?game=ponghauki)
describe seven links, one-step slides to the vacancy, and a win by blocking.
Culin's [1895 account](https://ignca.gov.in/Asi_data/11531.pdf#page=180) documents
a Canton board with six links. BuildPlay uses a seven-link board open on the
left, with Player 1 on the left, Player 2 on the right, and a draw on the third
occurrence with the same side to move. The opening now counts as the first
occurrence. The board centers tap and drag input on the legal stones and
vacancy, identifies the active player, and shows the last slide and result.

### Aadu Puli Attam v3

Export `declarative_ui.ui_code` from [pinned v2](https://buildplay.fun/games/6c5f4697-1ed7-4d52-a2e2-ce8349c9614a/versions/2)
as `ui.js` and apply [aadu-puli-attam-v2.patch](aadu-puli-attam-v2.patch) with
`patch -p1 --fuzz=0`. The artwork is passive so the declared tap targets
receive input. Labels fit the renderer's left-to-right SVG coordinate system.

### Aadu Puli Attam v2

Export [pinned v1](https://buildplay.fun/games/6c5f4697-1ed7-4d52-a2e2-ce8349c9614a/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui_instructions.txt` from `game_ui_rules`. Write sorted
two-space UTF-8 JSON and end each file with one LF. Apply
[aadu-puli-attam-v1.patch](aadu-puli-attam-v1.patch) with `patch -p1 --fuzz=0`.
The complete package is [aadu_puli_attam.json](../declarative/aadu_puli_attam.json).

The repair centers touch targets on the points and shows roles, legal tiger jumps,
placement progress, capture totals, recent actions and the result. The opening
follows the [Maryland Tamil Academy tournament setup](https://www.marylandtamilacademy.org/wp-content/uploads/2026/01/MTA-Art-and-Literary-Competitions-2026-v1.0.pdf#page=4).
The five-capture and blockade goals follow the
[Indian Heritage Centre activity guide](https://www.indianheritage.gov.sg/en/-/media/ihc2023/education/downloadable-resources/pdf/aadu-puli-aatam---printable.pdf#page=2).
BuildPlay also uses a goat stalemate draw and a 300-move cap.

### 7 Wonders: Cities v2

Export [pinned v1](https://buildplay.fun/games/4be8cf32-692d-4e27-af3d-85cc0010338e/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `ui_instructions.txt`
from `game_ui_rules` and `unit_tests.json` from the stored v1 authoring examples
and schemas. Normalize line endings to LF, write sorted two-space UTF-8 JSON,
and end each file with one LF. Apply [seven-wonders-cities-v1.patch](seven-wonders-cities-v1.patch)
with `patch -p1 --fuzz=0`. The resulting complete package is
[seven_wonders_cities.json](../declarative/seven_wonders_cities.json).

This 3–8 player variant uses sequential drafting, reusable local resources,
a shared card pool across three ages, simplified science scoring, automatic
Spy debt when a player has no coins, and Embassy immunity from fights with
immediate neighbors. The [Repos Production Cities rulebook](https://cdn.svc.asmodee.net/production-rprod/storage/downloads/games/7wonders-cities/en/7ci-en02-rules-1598902741Hvn9n.pdf)
documents the tabletop expansion. The portrait draft shows buildable cards,
costs, effects, Wonder progress and recent public actions. Shared matches use
the game's seeded shuffle for hidden hands and report every top scorer in the
terminal result.

### Golf (Face-Up Columns) v2

Export [pinned v1](https://buildplay.fun/games/f8f35127-856a-4351-a28a-f42d543b0c3c/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui_instructions.txt` from `game_ui_rules`. Write sorted
two-space UTF-8 JSON and end each file with one LF. Apply
[golf-face-up-columns-v1.patch](golf-face-up-columns-v1.patch) with
`patch -p1 --fuzz=0`. The complete package is
[golf_face_up_columns.json](../declarative/golf_face_up_columns.json).

The board stacks the two layouts, highlights legal draw and swap targets,
and offers stock-only discard and flip. It shows points for completed columns
and displays final turns and totals. BuildPlay uses one deal, a fixed face-up
left column, twos worth two, and final turns after a player goes out or the
stock runs dry. [Bicycle's Six Card Golf rules](https://lb.bicyclecards.com/how-to-play/six-card-golf)
and [Pagat's variations](https://www.pagat.com/draw/golf.html#six) describe the
draw-and-replace and column-scoring conventions.

### Goita v3

Export `declarative_ui.ui_code` from [pinned v2](https://buildplay.fun/games/b0d6e69b-00c5-4df6-ab87-9c83d241d87d/versions/2)
as `ui.js` and apply [goita-v2.patch](goita-v2.patch) with `patch -p1 --fuzz=0`.
The tile artwork is passive. The corresponding legal target receives the tap.

### Balloon Cup v2

Export [pinned v1](https://buildplay.fun/games/647191df-3e67-4531-8906-007a96b95687/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Export `ui_instructions.txt` from `game_ui_rules`.
Normalize line endings to LF, write sorted two-space UTF-8 JSON, and end each
file with one LF. Apply [balloon-cup-v1.patch](balloon-cup-v1.patch) with
`patch -p1 --fuzz=0`. The complete package is
[balloon_cup.json](../declarative/balloon_cup.json).

The portrait board shows playable cards, exact color slots on each side of
every hop, terrain scoring, trophy costs and holdings, and the reason the
match ended. BuildPlay uses optional trophy claims and fallback scoring when
all hops close or no available card can fill an open slot. The
[Kosmos / Rio Grande Games rulebook](https://www.themindcafe.sg/wp-content/uploads/1970/01/Balloon-Cup.pdf)
covers placement on either side, terrain scoring, and the trophy race.

### Goita v2

Export [pinned v1](https://buildplay.fun/games/b0d6e69b-00c5-4df6-ab87-9c83d241d87d/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `ui_instructions.txt`
from `game_ui_rules` and `unit_tests.json` from the v1 authoring package.
Normalize line endings to LF. Write sorted two-space UTF-8 JSON and end each
file with one LF. Apply [goita-v1.patch](goita-v1.patch) with
`patch -p1 --fuzz=0`. The complete package is
[goita.json](../declarative/goita.json).

BuildPlay uses a single deal with one-tile attacks and matching defenses.
A public play summary records the attack, defense, or attack that stood. The
board groups partners, highlights playable tiles, and shows passes and final
team points. The [Noto Goita Preservation Society rulebook](https://goita.jp/rule/)
describes the traditional paired-tile, 150-point match.

### Waterloo v2

Export [pinned v1](https://buildplay.fun/games/00fcd566-2b44-484b-bf92-afbac3520939/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `ui_instructions.txt`
from `game_ui_rules` and `unit_tests.json` from the v1 authoring package.
Normalize line endings to LF. Write sorted two-space UTF-8 JSON and end each
file with one LF. Apply [waterloo-v1.patch](waterloo-v1.patch) with
`patch -p1 --fuzz=0`. The complete package is
[waterloo.json](../declarative/waterloo.json).

BuildPlay's two armies retain four units each on a 5×5 board. Units step one
square orthogonally, and the stronger unit survives a clash. Equal units
both leave the board. Elimination or 36 actions ends the match, and total
remaining strength decides the result. The board names the active player,
shows legal destinations on selection or drag, and reports clashes and final
strength. The [Avalon Hill rulebook](https://obj.vassalengine.org/images/8/87/Waterloo_2nd_Edition_Rules.pdf)
describes the hex-map tabletop campaign.

### Stock Ticker v2

Export [pinned v1](https://buildplay.fun/games/4231e4ab-8645-4377-998d-59e07184dfa1/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Normalize the JavaScript line endings to LF and write
sorted two-space UTF-8 JSON. End each file with one LF and apply
[stock-ticker-v1.patch](stock-ticker-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/stock_ticker.json) includes the updated
examples, runtime schemas, and public-state flag.

The board shows legal trades alongside stock prices, reports the last action
and price changes, and displays the portfolio value used to decide the winner.
BuildPlay uses three stocks, one action per player per round, and six fixed
rounds. The original [Copp Clark rules](https://magisterrex.wordpress.com/wp-content/uploads/2014/07/stocktickerrules.pdf)
use a timed game with six stocks and dice-driven price changes and dividends.

### 1989: Dawn of Freedom v2

Export [pinned v1](https://buildplay.fun/games/967455e8-af67-4ba4-b3c3-74f639c4dd80/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `rules.txt` and
`ui_instructions.txt` from the published text and `unit_tests.json` from
the v1 authoring package. Normalize CRLF to LF, write sorted two-space UTF-8
JSON, and end files with LF. Apply
[1989-dawn-of-freedom-v1.patch](1989-dawn-of-freedom-v1.patch) with
`patch -p1 --fuzz=0`. The complete package is
[1989_dawn_of_freedom.json](../declarative/1989_dawn_of_freedom.json).

The board displays the existing six-region connections, named turns, scores,
reserve units, legal source and destination regions, and combat results.
Defenders who hold keep their units, and failed attackers retreat with one
unit lost. BuildPlay uses a nine-turn-per-player area-control variant.
[GMT Games rules preview](https://s3-us-west-2.amazonaws.com/gmtwebsiteassets/1989/1989-Rules-4a.pdf)

### Word Chain v2

Export [pinned v1](https://buildplay.fun/games/779526ec-6017-4665-9161-8162710e9e47/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Write sorted two-space
UTF-8 JSON and end each file with LF. Apply
[word-chain-v1.patch](word-chain-v1.patch) with `patch -p1 --fuzz=0`.
The complete authoring package is [word_chain.json](../declarative/word_chain.json).

The board shows the required starting letter, playable tiles, draw and
pass guidance, the last action, and the reason the match ended. It fits
all tiles in one view. BuildPlay uses 25 directed A–E tiles, five per
player to start, and a single draw that ends the turn. Fewest tiles
wins when everyone passes, with equal lowest hands tying.
[British Council word-chain activity](https://www.britishcouncil.com.sn/sites/default/files/k177_toolkit_for_english_connects_final_web.pdf#page=20)
· [Draw Dominoes variants](https://www.pagat.com/domino/line/draw.html)

### Binokel v2 and v3

Export [pinned v1](https://buildplay.fun/games/29d5395d-aabc-41be-acb6-eddfc6bf0fd6/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json`
without synthesized English, and `ui_instructions.txt` from `game_ui_rules`.
Write sorted two-space UTF-8 JSON and end each file with LF. Apply
[binokel-v1.patch](binokel-v1.patch) with `patch -p1 --fuzz=0`. The complete
authoring package is [binokel.json](../declarative/binokel.json).

The board shows the full hand, the named turn, the dabb and trump, and the
legal cards with a lead, follow, beat, trump, or discard prompt. The score
display identifies the previous trick winner, the final scores and the bid
result. The single-deal two-player variant keeps 48 cards, a four-card dabb,
and 22 tricks. Compare the bidding and trick rules in
[TSV Gussenstadt's tournament rules](https://tsvgussenstadt.de/wp-content/uploads/2025/05/Spielregeln-TSV-Binokelturnier-2025.pdf)
and [Pagat's Swabian rules](https://www.pagat.com/marriage/binokel.html), and
the separate [ASS Altenburger two-player variant](https://www.spielkarten.com/wp-content/uploads/2019/07/0_Binokel.pdf).

Apply [binokel-v2.patch](binokel-v2.patch) to the same export of pinned v2
for v3. It makes painted cards and highlights passive so the only offered
card actions are the legal targets.

### Hungarian Tarokk v3

Export [pinned v2](https://buildplay.fun/games/47dd71a8-15be-4640-af59-adbf27621214/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code` or `assets`,
and `translations.json` without synthesized English. Write sorted two-space
UTF-8 JSON and end each file with LF. Apply
[hungarian-tarokk-v2.patch](hungarian-tarokk-v2.patch) with
`patch -p1 --fuzz=0` and rejoin the card assets. The complete source is in
[tarokk.json](../declarative/tarokk.json).

The four-deal Paskievics table applies the compulsory Kontra when the
declarer finishes speaking after calling a trump another player discarded.
The board shows the resulting multiplier and solo contract, counts talon
cards on larger bid buttons, and names trick winners and tied match winners.
[Paskievics rules](https://www.pagat.com/tarot/xx-hivas.html) ·
[Tarokk Cup rules](https://tarokk.hu/T_tajekoztatok/Pasvievics_versenyszabalyzat_2018_mod2c.pdf)

### Lords of Waterdeep: Scoundrels of Skullport v4

Export [pinned v3](https://buildplay.fun/games/fd489e37-b789-4b14-8ad7-7e45a743f2ba/versions/3)
as `server.js`. Apply [the deck shuffle repair](scoundrels-of-skullport-v3-decks.patch)
with `patch -p1 --fuzz=0`.

The quest and intrigue decks use the match random stream. Rematches with
different seeds can start with different hands, and replays with the same
seed reproduce the same decks.

### Lords of Waterdeep: Scoundrels of Skullport v3

Export [pinned v2](https://buildplay.fun/games/fd489e37-b789-4b14-8ad7-7e45a743f2ba/versions/2)
as `ui.js` and `presentation.json` without `ui_code`. Write sorted two-space
UTF-8 JSON and a final LF. Apply
[scoundrels-of-skullport-v2.patch](scoundrels-of-skullport-v2.patch) with
`patch -p1 --fuzz=0`.

The board shows the current player's adventurers, highlights legal buildings
and affordable quests, and marks missing quest resources. Long hands stay
within the board through page controls. Blackmail and Sabotage show the target
prompt in the status line and restrict input to legal targets and Cancel.

### Lords of Waterdeep: Scoundrels of Skullport v2

Export [pinned v1](https://buildplay.fun/games/fd489e37-b789-4b14-8ad7-7e45a743f2ba/versions/1)
as `server.js`, `translations.json` without synthesized English, and
`ui_instructions.txt` from `game_ui_rules`. Normalize line endings to LF and
write sorted two-space UTF-8 JSON with a final LF. Apply
[scoundrels-of-skullport-v1.patch](scoundrels-of-skullport-v1.patch) with
`patch -p1 --fuzz=0`.

The game reports wins and draws to the Portal at the end of round eight.
Computer players account for empty decks and immediate score changes when
picking buildings and can use Blackmail to take a single gold. The translated
instructions explain setup, target selection, consecutive passes, and scoring
for BuildPlay's simplified variant.
[Base rules](https://media.wizards.com/downloads/dnd/DnD_LOW_Rulebook_EN.pdf)
· [Expansion rules](https://media.wizards.com/downloads/dnd/SOS_Rulebook.pdf)

### Jaipur v5

Export the server source as `server.js` from [pinned v4](https://buildplay.fun/games/71a55e91-f9cf-48bd-a53a-ba6a64d6c759/versions/4)
and `unit_tests.json` from the v4 authoring package. Normalize line endings
to LF and write sorted two-space UTF-8 JSON with a final LF. Apply
[jaipur-v4.patch](jaipur-v4.patch) with `patch -p1 --fuzz=0`.

The leather pile starts with nine tokens, bringing the total to 38.
The existing examples show the corrected setup.
[Space Cowboys setup](https://cdn.svc.asmodee.net/production-spacecowboys/uploads/2025/11/Rules-JAIPUR-12x17-Version-EN_BD.pdf#page=3)

### Jaipur v4

Export [pinned v3](https://buildplay.fun/games/71a55e91-f9cf-48bd-a53a-ba6a64d6c759/versions/3)
as `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Normalize line endings
to LF and write sorted two-space UTF-8 JSON with a final LF. Apply
[jaipur-v3.patch](jaipur-v3.patch) with `patch -p1 --fuzz=0`.

The narrow board identifies the active trader, shows which trades and
sales can be completed, and reports the previous round's winner and score.
Exchange counts and sale previews update as players select cards.

### Jaipur v3

Export [pinned v2](https://buildplay.fun/games/71a55e91-f9cf-48bd-a53a-ba6a64d6c759/versions/2)
as `server.js`, `translations.json` without synthesized English, and
`ui_instructions.txt` from `game_ui_rules`. Normalize line endings to LF and
write sorted two-space UTF-8 JSON with a final LF. Apply
[jaipur-v2.patch](jaipur-v2.patch) with `patch -p1 --fuzz=0`.

Taking a good from an empty token pile now gets a finite computer-player
ranking. The turn instructions explain the seven-card hand limit and the
requirements for exchanges and premium sales in all eight locales.
[Space Cowboys rules](https://www.spacecowboys-games.com/game/jaipur/)

### No Thanks! v2

Export [pinned v1](https://buildplay.fun/games/c6544daa-49e9-4dab-91a1-7bf726630cdb/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `unit_tests.json`
from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/c48cb0e/games/declarative/no_thanks.json).
Write sorted two-space UTF-8 JSON and a final LF. Apply
[no-thanks-v1.patch](no-thanks-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the board in the [authoring package](../declarative/no_thanks.json)
with `python3 tools/build_archived_auction_games.py no_thanks`.

The base game has three to seven seats, nine cards set aside, private chips,
and an immediate repeat turn after taking a card. BuildPlay starts with the
first seat. Equal lowest scores share the win. The board shows the price
of passing, the previous move, and each player's final score on a compact
table. [AMIGO rulebook](https://blog.amigo-spiele.de/content/ap/rule/02455-GB-AmigoRule.pdf)

### Dragon Dice v2

Export [pinned v1](https://buildplay.fun/games/170b7b49-67c7-45a9-9eef-7a1710715a36/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `rules.txt` and
`ui_instructions.txt` from the published text. Export `unit_tests.json`
from the v1 authoring package. Normalize CRLF to LF, use sorted two-space
UTF-8 JSON for the exported files and end each file with LF. Apply
[dragon-dice-v1.patch](dragon-dice-v1.patch) with `patch -p1 --fuzz=0`.

BuildPlay's dice duel uses three eight-sided dice per player, one optional
reroll of the lowest die and a nine-round cap. Hands of equal rank compare
by total. The board shows named hands and scores, marks the reroll die,
and reports the previous round's result. SFR's tabletop game uses dice
armies to capture terrain. [SFR rulebooks](https://www.dragondice.com/rules.php)

### Extinction Chess v2

Export [pinned v1](https://buildplay.fun/games/cb4972f9-4b54-4ac6-8cc7-9ceacb59bd73/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code` or `assets`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `description.txt` from `description`,
`tutorial.json` from `tutorial_html` and `tutorial_text` as `html` and `text`,
and `unit_tests.json` from the stored v1 authoring package.
Write sorted two-space UTF-8 JSON and end each file with LF. Apply
[extinction-chess-v1.patch](extinction-chess-v1.patch) with
`patch -p1 --fuzz=0` and rejoin the board assets.

The repair centers legal targets, shows whose turn it is, names promotion
choices, records the last move and explains extinction and draw outcomes. The
rules now enforce the existing move schema's required promotion field. The
tutorial explains the board controls and the catalog describes all six types.

### Spite and Malice v4

Export `declarative_ui.ui_code` as `ui.js` from
[pinned v3](https://buildplay.fun/games/7cb1322e-1c9d-4d59-841d-1d52ed5c05ed/versions/3).
Apply [spite-and-malice-v3.patch](spite-and-malice-v3.patch) with
`patch -p1 --fuzz=0`. The card art and empty slots explicitly declare no
actions so the portal sends taps to the legal selection and destination
targets.

### Spite and Malice v3

Export [pinned v2](https://buildplay.fun/games/7cb1322e-1c9d-4d59-841d-1d52ed5c05ed/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code` or `assets`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `unit_tests.json` from the stored v2 authoring
package. Normalize line endings to LF, write sorted two-space UTF-8 JSON,
and end each file with LF. Apply [spite-and-malice-v2.patch](spite-and-malice-v2.patch)
with `patch -p1 --fuzz=0` and rejoin the unchanged card assets.

The BuildPlay variant uses two to five seats, ten-card stocks, four shared
build piles, wild kings, and a 30-turn-per-seat limit. The board uses larger
touch targets, shows the next rank and any king's assigned rank, and reports
the last play and the reason the match ended. The server reports wins and
stock-count ties even in free matches.
[Pagat rules and variants](https://www.pagat.com/patience/spitemal.html) ·
[SpiteNET rules and options](https://www.spitenet.com/smqhelp.htm)

### Barnyard Relay v3

Export [pinned v2](https://buildplay.fun/games/42d54dbe-8543-431c-8c8c-ed2268b904d0/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `unit_tests.json` from the
[v2 authoring package](https://github.com/yoav-zibin/course/blob/5550c38/games/declarative/barnyard_relay.json).
Write sorted two-space UTF-8 JSON and end each file with LF. Apply
[barnyard-relay-v2.patch](barnyard-relay-v2.patch) with `patch -p1 --fuzz=0`.
The [regenerated authoring package](../declarative/barnyard_relay.json)
includes the patched fields. Keep the published cover and gallery when merging
the PATCH candidate.

BuildPlay's original cooperative game uses three or four seats, a seven-symbol
trail that may repeat symbols, and four chances. Each reveal adds exactly one
symbol, and an explicit hide action starts recall. A wrong guess costs one
chance and leaves the team at the same symbol. The board shows the current
turn, the last guess, and the team result. Hasbro's Simon uses the related
mechanic of repeating a sequence in order. [Hasbro's Simon rules](https://instructions.hasbro.com/en-us/instruction/simon-game)

### Pool Checkers v2

Export [pinned v1](https://buildplay.fun/games/ae79c75b-a026-401d-a9b1-e577cde31a05/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`ui_instructions.txt` from `game_ui_rules`, and `translations.json` without
synthesized English. Export `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/1737dc9b670f463b33e1a659f847467a1bb6605f/games/declarative/pool_checkers.json).
Use sorted two-space UTF-8 JSON and one final newline per file. Apply
[pool-checkers-v1.patch](pool-checkers-v1.patch) with `patch -p1 --fuzz=0`.
The [complete updated import](../declarative/pool_checkers.json) includes the
same changes.

BuildPlay uses American Pool with automatic draw adjudication. Dark moves
first. Captures are compulsory, and men can jump backward and crown only
if they finish on the far rank. The setup move for a counted king ending
starts its counter at zero. The board marks legal pieces and landings,
previews each jump, and shows the last accepted route and result.
[APCA tournament rules](https://web.archive.org/web/20210614152121/http://americanpoolcheckers.us/index.php/history/apca-tournament-rules-of-play) ·
[FMJD variant survey](https://www.fmjd.org/downloads/variants/Checkers_families_and_rules_28-9-2018.pdf#page=12)

### Auction Whist v2

Export [pinned v1](https://buildplay.fun/games/5445e658-3052-4e91-b273-6b7e713bce21/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use sorted two-space UTF-8
JSON and a final newline per file. Apply
[auction-whist-v1.patch](auction-whist-v1.patch) with `patch -p1 --fuzz=0`.

BuildPlay uses one auction and one deal, with opposite seats as partners.
Each bid names a trump suit and commits the partnership to six tricks plus
the bid. The last seat must bid after three passes. The table shows distinct
legal bids, the acting player, partnership trick totals, and whether the
contract succeeded. Bid validation accepts either JSON key order, and
computer players can pass when raising would exceed their estimate.
[Bicycle Whist rules](https://bicyclecards.com/how-to-play/whist) ·
[Pagat Auction Whist group](https://www.pagat.com/auctionwhist/)

### Three Thirteen v2

Export [pinned v1](https://buildplay.fun/games/a4dd2a36-7836-470c-8d76-b7a9d507536b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`rules.txt` and `ui_instructions.txt` from the published text. Export
`translations.json` without synthesized English and `unit_tests.json` from
the stored v1 authoring package. Normalize CRLF to LF and write sorted
two-space UTF-8 JSON with a final LF. Apply
[three-thirteen-v1.patch](three-thirteen-v1.patch) with `patch -p1 --fuzz=0`.

BuildPlay uses two decks for two to four seats and eleven rounds. The wild
rank follows the number of cards dealt, aces are low, and the lowest penalty
total wins. Equal lowest totals tie. The five-turns-per-seat cap scores a
round where nobody goes out. Going out on that last scheduled turn now
gives each opponent their final turn. The board fits the hand into two rows,
marks wild cards and go-out discards, and shows the draw or discard phase,
public actions, round penalties and the final result.
[Pagat rules](https://www.pagat.com/rummy/3-13.html) ·
[Tournament Rook rules](https://www.tournament-rook.com/ThreeThirteen/rulesforplay.html)

### Dominion: Seaside v2

Export [pinned v1](https://buildplay.fun/games/e9748f6a-df2a-4ba8-9694-d2ac733bf333/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`rules.txt` from `game_logic_rules`, `ui_instructions.txt` from `game_ui_rules`,
and `translations.json` without synthesized English. Export `unit_tests.json`
from the stored authoring package. Use sorted two-space UTF-8 JSON and one
final newline per file. Apply [dominion-seaside-v1.patch](dominion-seaside-v1.patch)
with `patch -p1 --fuzz=0`.

The two- to four-player BuildPlay variant uses a fixed eight-pile supply,
automatic treasure, custom Fishing Village effects, immediate pile endings,
a 30-turn cap per player, and shared ties. Wharf's bonus draw now happens at
the start of the next turn. The board groups copies, shows cost and stock,
and displays the latest move, the end condition, and everyone's score.
[Rio Grande Games' Seaside rules](https://www.riograndegames.com/wp-content/uploads/2013/02/Dominion-Seaside-Rules.pdf) ·
[Dominion base rules](https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2E.pdf)

### Hi Ho! Cherry-O v3

Export `declarative_ui.ui_code` verbatim as `ui.js` from
[pinned v2](https://buildplay.fun/games/d5597f8b-93a5-4a07-b805-369fb4779184/versions/2)
and apply [hi-ho-cherry-o-v2.patch](hi-ho-cherry-o-v2.patch) with
`patch -p1 --fuzz=0`. The bucket and cherry markers are decorative. Spin is
the only interactive control on the game board.

### Hi Ho! Cherry-O v2

Export [pinned v1](https://buildplay.fun/games/d5597f8b-93a5-4a07-b805-369fb4779184/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`ui_instructions.txt` from `game_ui_rules`, and `translations.json` without
synthesized English. Export `unit_tests.json` from the v1 authoring package.
Use sorted two-space UTF-8 JSON and one final newline per file. Apply
[hi-ho-cherry-o-v1.patch](hi-ho-cherry-o-v1.patch) with `patch -p1 --fuzz=0`.
Rebuild the [board](../declarative/hi_ho_cherry_o.json) with
`python3 tools/build_archived_collection_games.py hi_ho_cherry_o`.

BuildPlay seats two to four players, starts with the first seat, and draws
after 400 spins without a winner. Its bird returns one cherry and its dog
returns up to two. The board names the player whose turn it is and reports
the spinner face and actual change in the player's bucket.
[Winning Moves rules](https://winning-moves.com/images/HiHo_Rules_2020.pdf#page=2)

### Brazilian Draughts v5

Export [pinned v4](https://buildplay.fun/games/2d9e678c-9315-4263-b1c6-02db2658b758/versions/4)
as `server.js` and `ui.js` with one final newline, `presentation.json` with
`ui_code` removed, `ui_instructions.txt` from `game_ui_rules`,
`translations.json` without synthesized English, and `unit_tests.json` from
the stored import package. Use sorted two-space UTF-8 JSON with a final newline
and apply [brazilian-draughts-v4.patch](brazilian-draughts-v4.patch)
with `patch -p1 --fuzz=0`.

The two-player Brazilian 64-square variant uses compulsory maximum capture,
backward capture by men, flying kings, and crowning at the end of a move.
BuildPlay draws after 200 individual turns if there is no winner. The board
shows the legal pieces, required captures and remaining jumps, with the
accepted route available for replay. A drop uses the dragged piece's origin,
and the server reports wins and draws independently of the token pot.
[FMJD rules](https://www.fmjd.org/downloads/64cb/Official_Rules_of_the_game_in_64_classic_draughts.pdf#page=3) ·
[Brazilian confederation rules](https://midiasstoragesec.blob.core.windows.net/001/2019/04/cbjd-regras-damas-010113.pdf#page=3)

### Sedma v2

Export [pinned v1](https://buildplay.fun/games/294a33ac-3a7b-42ff-941e-4a43596bd308/versions/1)
as verbatim `server.js` and `ui.js`, `presentation.json` without `ui_code`,
and `translations.json` without synthesized English. Export
`unit_tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/c8cdf06b270d1ae81b4ef894d5fef5eef50e628d/games/declarative/sedma.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[sedma-v1.patch](sedma-v1.patch) with `patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/sedma.json) with
`python3 tools/build_archived_trick_games.py sedma`.

BuildPlay uses two players, three deals, two cards per trick, wild sevens,
and 90 points per deal including the 10-point last trick. New matches
shuffle from the platform's seeded randomness. The board shows legal
cards, replies that take the trick, deal points and match totals, and the
final trick of each deal.
[Pagat's Sedma rules](https://www.pagat.com/sedma/sedma.html)

### Coloretto v3

Export [version 1](https://buildplay.fun/games/d8f4cdc3-d640-4c7d-bb81-8526d65b3a5b/versions/1)
as verbatim `server.js` and `ui.js`, `presentation.json` without `ui_code`,
`rules.txt` from `game_logic_rules`, `ui_instructions.txt` from `game_ui_rules`,
and `translations.json` without synthesized English. Export
`unit_tests.json` from the stored import package. Use sorted two-space UTF-8
JSON and a final newline. Apply [coloretto-v1.patch](coloretto-v1.patch)
with `patch -p1 --fuzz=0` for v2, then apply
[coloretto-v2.patch](coloretto-v2.patch) for v3.

The three- to five-player BuildPlay variant uses three equivalent jokers,
automatic joker assignment, and standard scoring. The final-round marker
now sits above the last 16 cards. Legal row actions appear alongside their
cards, with visible collections, turn status, the last move, and final scores.
The collection displays three bonus cards as `3×+2`.
[ABACUSSPIELE rulebook](https://abacusspiele.de/wp-content/uploads/2020/06/ColorettoJub_Regel_GB_low.pdf)

### Hero Realms v2

Export [pinned v1](https://buildplay.fun/games/77966bda-b2cc-443c-acf7-1e2c22a33f88/versions/1)
as verbatim `server.js` and `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `unit_tests.json` from
the stored import package, and `ui_instructions.txt` from `game_ui_rules`
with a trailing newline. Write JSON as sorted two-space UTF-8 with one
final newline. Apply [hero-realms-v1.patch](hero-realms-v1.patch) with
`patch -p1 --fuzz=0`.

BuildPlay uses a simplified two- to four-player free-for-all with five-card
hands, a four-slot market, one purchase per turn, and a 30-turn limit.
The board marks attack targets and affordable purchases, reports the latest
action, and shows the final standing. The server reports wins and draws
independently of stakes.
[Wise Wizard Games base rules](https://www.herorealms.com/base-game-rules) ·
[Multiplayer rules](https://www.herorealms.com/multiplayer)

### Dominion: Allies v2

Export [version 1](https://buildplay.fun/games/0dbf4ad7-c153-4349-b9e4-acb8aa458c30/versions/1)
as verbatim `server.js` and `ui.js`. Export `presentation.json` without
`ui_code`, `rules.txt` from `game_logic_rules`, `ui_instructions.txt` from
`game_ui_rules`, and `translations.json` without synthesized English. Export
`unit_tests.json` from the stored import package. Write JSON with sorted keys,
two-space UTF-8 indentation and a final newline. Apply
[dominion-allies-v1.patch](dominion-allies-v1.patch) with `patch -p1 --fuzz=0`.

BuildPlay uses a fixed eight-pile supply, custom Courier and Townsfolk effects,
two recruitable Allies, automatic treasure and a 30-turn cap per player.
Played Actions stay in play through cleanup. The board distinguishes purchases
from Favor gains, displays Ally costs and effects, and shows the latest accepted
move, the end condition and everyone's score.
[Rio Grande Games' Dominion rules](https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2E.pdf) ·
[Allies expansion rules](https://www.riograndegames.com/wp-content/uploads/2021/09/Dominion-Allies-Rules.pdf)

### Dominion: Allies v3

Export `server_code` from [version 2](https://buildplay.fun/games/0dbf4ad7-c153-4349-b9e4-acb8aa458c30/versions/2)
as `server.js` and apply [the shuffle repair](dominion-allies-v2-shuffle.patch)
with `patch -p1 --fuzz=0`. Opening decks and discard reshuffles use the
game runtime's match-specific random stream. Card counts and schemas are
unchanged.

### Catan: Cities & Knights v2

Export [version 1](https://buildplay.fun/games/05c3a0f8-45e4-4de4-b150-eec40ddbb5c3/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`rules.txt` from `game_logic_rules`, `ui_instructions.txt` from `game_ui_rules`,
`translations.json` without synthesized English, and `unit_tests.json` from
the stored import package. Use sorted two-space UTF-8 JSON and one final LF.
Apply [catan-cities-and-knights-v1.patch](catan-cities-and-knights-v1.patch)
with `patch -p1 --fuzz=0`.

The fixed ring, one action per turn, scoring, and 50-turn limit remain part
of the BuildPlay variant. A building blocks an opponent's road extension.
The board marks legal placements and shows the latest action and final result.
[CATAN's expansion rules](https://www.catan.com/cities-knights) ·
[CATAN's road FAQ](https://www.catan.com/faq/catan)

### Catan: Explorers & Pirates v2

Export [version 1](https://buildplay.fun/games/24bb0fb8-c1f2-488f-ad44-0f25dcabae64/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`ui_instructions.txt` from `game_ui_rules`, `translations.json` without
synthesized English, and `unit_tests.json` from the stored import package.
Use sorted two-space UTF-8 JSON and one final newline per file. Apply
[catan-explorers-and-pirates-v1.patch](catan-explorers-and-pirates-v1.patch)
with `patch -p1 --fuzz=0`.

BuildPlay uses two sea hexes, preset settlements and ships, and one action
after each roll. A player wins at 10 points or by leading after 50 turns.
The board shows legal actions and costs, roll yields, the last action, and
final scores. The rules send an explicit win or draw to the platform.
[CATAN's expansion rulebook](https://www.catan.com/sites/default/files/2021-06/catan_e_p_2020_merged_200707.pdf)
and [FAQ](https://www.catan.com/faq/explorer-pirates) describe the tabletop scenarios.

### Chickenfoot, Nine Men's Morris, Sebastopol, Bid Euchre

- **Chickenfoot v14.** Export [version 13](https://buildplay.fun/games/bd04e481-919c-4a25-8f17-81921e5d5fbf/versions/13) as `strings.json`, `translations.json`, `ui.js`.
  Apply [chickenfoot-v13-player-repair.patch](chickenfoot-v13-player-repair.patch). Show eligible ends and explain the opening restriction before drawing or passing.
- **Nine Men's Morris v6.** Export [version 5](https://buildplay.fun/games/981859e6-a0e8-48e2-9814-bcbe0ca3806f/versions/5) as `strings.json`, `translations.json`, `ui.js`.
  Apply [nine-mens-morris-v5-player-repair.patch](nine-mens-morris-v5-player-repair.patch). Name the mill capture and its board point in live play and history.
- **Sebastopol v9.** Export [version 8](https://buildplay.fun/games/f06011b5-3444-4a20-af9d-83eac8d9de25/versions/8) as `server.js`, `strings.json`, `translations.json`, `ui.js`, `unit_tests.json`.
  Apply [sebastopol-v8-player-repair.patch](sebastopol-v8-player-repair.patch). Record and display the last public play or pass, including seat and arm.
- **Bid Euchre v5.** Export [version 4](https://buildplay.fun/games/991a0540-4850-4a21-a0af-f2b822cc7663/versions/4) as `strings.json`, `translations.json`, `ui.js`.
  Apply [bid-euchre-v4-player-repair.patch](bid-euchre-v4-player-repair.patch). Give the bidder and contract separate lines so both remain readable.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Dead Man's Draw v2

Export [pinned v1](https://buildplay.fun/games/62779de1-98dc-4497-95dd-ffa0cbbe1364/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`. Export
`unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/e7e86bd79341730dc285aac6111202c2f1870876/games/declarative/dead_mans_draw.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[dead-mans-draw-v1.patch](dead-mans-draw-v1.patch) with `patch -p1 --fuzz=0`.
Rebuild the presentation with `python3 tools/build_archived_tactical_cards.py dead_mans_draw`.

The two-player variant keeps the trait cards out. The Chest-and-Key bonus
shuffles the discard pile before drawing. The board highlights mandatory
card choices, marks choices that cause a bust, and shows each bank's points
and card count. [Mayday Games rulebook](https://cdn.shopify.com/s/files/1/1098/0948/files/DMD_Rulebook.pdf?14247438916855222815=)

### Dominion: Guilds v2

Export [version 1](https://buildplay.fun/games/76653407-718d-4303-995f-0ab8ef16a67b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`rules.txt` from `game_logic_rules`, `ui_instructions.txt` from `game_ui_rules`,
`translations.json` without synthesized English, and `unit_tests.json` from
the stored import package. Use sorted two-space UTF-8 JSON and one final LF.
Apply [dominion-guilds-v1.patch](dominion-guilds-v1.patch) with
`patch -p1 --fuzz=0`.

BuildPlay uses an eight-pile supply, automatic treasure and coin-token
payments, simplified Baker and Butcher effects, a 30-turn limit per player,
and draws on tied scores. Played Actions stay in play until cleanup. The
board groups matching cards, shows prices and stock, and identifies legal
choices and the last accepted move.
[Dominion Second Edition rules](https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2E.pdf) ·
[Guilds expansion rules](https://www.riograndegames.com/wp-content/uploads/2015/03/Cornguilds.pdf)

### Dominion: Guilds v3

Export `server_code` from [pinned v2](https://buildplay.fun/games/76653407-718d-4303-995f-0ab8ef16a67b/versions/2)
as `server.js` and apply [the shuffle repair](dominion-guilds-v2-shuffle.patch)
with `patch -p1 --fuzz=0`. Opening decks and discard reshuffles use the
match random stream.

### Dominion: Dark Ages v2

Export [version 1](https://buildplay.fun/games/2dbee60c-cf14-4d97-a5d7-b475455ee65f/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`rules.txt` from `game_logic_rules`, `ui_instructions.txt` from `game_ui_rules`,
`translations.json` without synthesized English, and `unit_tests.json` from
the version’s stored import package. Use sorted two-space UTF-8 JSON and one
trailing newline per file. Apply [dominion-dark-ages-v1.patch](dominion-dark-ages-v1.patch)
with `patch -p1 --fuzz=0`.

BuildPlay keeps its fixed eight-pile supply, Shelter starts, automatic
treasure accounting, simplified action effects, and 30-turn limit per player.
Played action cards stay in play through cleanup. The board groups identical
cards, highlights authoritative purchases, and shows the last accepted move
and the final scores. [Rio Grande Games’ Dominion rulebook](https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2E.pdf)
and [Dark Ages rulebook](https://www.riograndegames.com/wp-content/uploads/2022/03/Dominion-Rules-DarkAges.pdf)
describe the tabletop game.

### Dominion: Dark Ages v3

Export `server_code` from [pinned v2](https://buildplay.fun/games/2dbee60c-cf14-4d97-a5d7-b475455ee65f/versions/2)
as `server.js` and apply [the shuffle repair](dominion-dark-ages-v2-shuffle.patch)
with `patch -p1 --fuzz=0`. Opening decks and discard reshuffles use the
match-specific random stream, with the same cards and state schemas.

### Dominion: Adventures v2

Export [version 1](https://buildplay.fun/games/ccc9d64a-91f6-4f35-ad19-c3f1a7f120d4/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`rules.txt` from `game_logic_rules`, `ui_instructions.txt` from `game_ui_rules`,
`translations.json` without synthesized English, and `unit_tests.json` from the
version’s stored import package. Use sorted two-space UTF-8 JSON and one trailing
newline per file. Apply [dominion-adventures-v1.patch](dominion-adventures-v1.patch)
with `patch -p1 --fuzz=0`.

The repair keeps the simplified Traveller paths, Event effects and scoring.
Played Actions stay out of reshuffles through cleanup. Computer opponents can
buy a Traveller in the opening. The board groups identical cards, shows prices,
remaining stock and the last accepted action, and guides the Lost Arts choice.

### Dominion: Adventures v3

Export `server_code` from [pinned v2](https://buildplay.fun/games/ccc9d64a-91f6-4f35-ad19-c3f1a7f120d4/versions/2)
as `server.js` and apply [the shuffle repair](dominion-adventures-v2-shuffle.patch)
with `patch -p1 --fuzz=0`. Opening decks and discard reshuffles use the
match random stream.

### Hangman v4

Export [pinned v3](https://buildplay.fun/games/bc6adadc-c9c6-4dda-a22a-233aa0528f56/versions/3)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` without
`ui_code`, `translations.json` without synthesized English, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8
JSON and one trailing LF per file. Apply
[hangman-v3-compact-board.patch](hangman-v3-compact-board.patch) with
`patch -p1 --fuzz=0`. Regenerate the presentation in
[hangman.json](../declarative/hangman.json) with
`python3 tools/build_archived_letter_puzzles.py hangman`.

BuildPlay gives two players one shared English word and separate six-miss
counters. They alternate picking unused letters. The final reveal or the
other player's sixth miss wins the match. The
[Milton Bradley handheld rules](https://www.hasbro.com/common/instruct/HandHeldHangman.PDF)
describe choosing letters for a computer-selected word, filling matching
blanks, and ending when the word or drawing is complete.

The compact board enlarges letter keys on narrow screens, marks hits and
misses with symbols, identifies the active player, and shows the winning
word and how the match ended.

### Hangman v4 catalog description

Export `description.txt` from pinned v3 and use the `translations.json`
produced by the v4 board patch above. Use sorted two-space UTF-8 JSON and
one trailing LF per file. Apply
[hangman-v4-description.patch](hangman-v4-description.patch) with
`patch -p1 --fuzz=0`. The metadata edit keeps game version 4 and explains
the shared word and the two ways to win.

### Hangman, Oh Hell!, Bid Euchre

- **Hangman v3.** Export [version 2](https://buildplay.fun/games/bc6adadc-c9c6-4dda-a22a-233aa0528f56/versions/2) as `ui.js`.
  Apply [hangman-v2-player-repair.patch](hangman-v2-player-repair.patch). Attach keyboard actions to the visible letter tiles.
- **Oh Hell! v4.** Export [version 3](https://buildplay.fun/games/14f4ea16-1c8e-4526-89cb-fdb7ae3d2e93/versions/3) as `ui.js`.
  Apply [oh-hell-v3-player-repair.patch](oh-hell-v3-player-repair.patch). Show a single current-trick counter.
- **Bid Euchre v4.** Export [version 3](https://buildplay.fun/games/991a0540-4850-4a21-a0af-f2b822cc7663/versions/3) as `strings.json`, `translations.json`, `ui.js`.
  Apply [bid-euchre-v3-player-repair.patch](bid-euchre-v3-player-repair.patch). Name the winning bidder alongside the team’s contract and trump.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Hangman, Spades, Whist, Bid Euchre, Oh Hell!, Pinochle, Black Maria, Dos, Battleship, Chutes & Ladders, Yahtzee

- **Hangman v2.** Export [version 1](https://buildplay.fun/games/bc6adadc-c9c6-4dda-a22a-233aa0528f56/versions/1) as `rules.txt`, `server.js`, `translations.json`, `tutorial.json`, `ui.js`, `unit_tests.json`.
  Apply [hangman-v1-player-repair.patch](hangman-v1-player-repair.patch). Count wrong guesses separately for each player.
- **Spades v5.** Export [version 4](https://buildplay.fun/games/bd529179-8b31-4710-ae50-75e66a48d8b0/versions/4) as `ui.js`.
  Apply [spades-v4-player-repair.patch](spades-v4-player-repair.patch). Show complete played-card player names.
- **Whist v9.** Export [version 8](https://buildplay.fun/games/495cfc33-148a-4ffd-98e7-14b0a494bc52/versions/8) as `ui.js`.
  Apply [whist-v8-player-repair.patch](whist-v8-player-repair.patch). Show complete played-card player names.
- **Bid Euchre v3.** Export [version 2](https://buildplay.fun/games/991a0540-4850-4a21-a0af-f2b822cc7663/versions/2) as `ui.js`.
  Apply [bid-euchre-v2-player-repair.patch](bid-euchre-v2-player-repair.patch). Show complete played-card player names.
- **Oh Hell! v3.** Export [version 2](https://buildplay.fun/games/14f4ea16-1c8e-4526-89cb-fdb7ae3d2e93/versions/2) as `ui.js`.
  Apply [oh-hell-v2-player-repair.patch](oh-hell-v2-player-repair.patch). Show complete played-card player names.
- **Pinochle v4.** Export [version 3](https://buildplay.fun/games/b3e41b89-4c88-4a50-829e-17a84b658284/versions/3) as `ui.js`.
  Apply [pinochle-v3-player-repair.patch](pinochle-v3-player-repair.patch). Show complete played-card player names.
- **Black Maria v3.** Export [version 2](https://buildplay.fun/games/c0607c4d-a19a-4412-af32-2735b11d06ee/versions/2) as `ui.js`.
  Apply [black-maria-v2-player-repair.patch](black-maria-v2-player-repair.patch). Show complete played-card player names.
- **Dos v11.** Export [version 10](https://buildplay.fun/games/1273748c-c263-4080-bd5b-8a26c5390494/versions/10) as `strings.json`, `translations.json`, `ui.js`.
  Apply [dos-v10-player-repair.patch](dos-v10-player-repair.patch). Drop unused chess and checkers strings and their translations.
- **Battleship v9.** Export [version 8](https://buildplay.fun/games/c0db7c63-6643-4643-91c6-c22f4f0a0ced/versions/8) as `strings.json`, `translations.json`.
  Apply [battleship-v8-player-repair.patch](battleship-v8-player-repair.patch). Drop unused chess and checkers strings and their translations.
- **Chutes & Ladders v9.** Export [version 8](https://buildplay.fun/games/88301920-51b3-4588-aa64-f8f6e3150a59/versions/8) as `strings.json`, `translations.json`.
  Apply [chutes-ladders-v8-player-repair.patch](chutes-ladders-v8-player-repair.patch). Drop unused chess and checkers strings and their translations.
- **Yahtzee v3.** Export [version 2](https://buildplay.fun/games/fa3650a5-ef8e-4688-9306-ffa270baecd5/versions/2) as `server.js`, `ui.js`, `unit_tests.json`.
  Apply [yahtzee-v2-player-repair.patch](yahtzee-v2-player-repair.patch). Identify the owner of the dice and keep the viewer’s scorecard separate from the active player’s card.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Brusquembille v2

Export [pinned v1](https://buildplay.fun/games/543f7905-0b8c-4094-9336-f7f3a345c465/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`.
Export `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/63e4fc665e396f0888da7e86c4245a71fdf3f793/games/declarative/brusquembille.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Keep the JavaScript
verbatim. Apply [brusquembille-v1.patch](brusquembille-v1.patch) with
`patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/brusquembille.json) with
`python3 tools/build_archived_trick_games.py brusquembille`.

BuildPlay uses the two-player, one-deal card-points game, with free choice of
card, winner-first draws and a draw at 60–60. Parlett describes the related
two-player game with side payments. The board shows the stock, the last
trick and its points, and both final scores. The shuffle uses the match seed
so rematches between the same players can have different deals.
[The Penguin Book of Card Games](https://rexresearch1.com/CardGamesLibrary/PenguinBookCardGames.pdf#page=364)

### Ninety-Nine (Trick-Taking) v3

Export [pinned v2](https://buildplay.fun/games/9679551f-f640-43fe-8a08-d7a7116e4404/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use sorted two-space UTF-8
JSON and one final LF per file. Apply [the repair](ninety-nine-trick-v2.patch)
with `patch -p1 --fuzz=0`. The [authoring package](../declarative/ninety_nine_trick.json)
embeds the rules and reducer with `python3 tools/build_archived_trick_games.py ninety_nine_trick`.

The table shows the live bid total, confirmed bids including zero, legal cards,
the last trick, and deal results. The last trick stays visible at the deal
boundary. Top-scoring seats share the reported match win. BuildPlay uses
Parlett's three-player, 36-card rules with three deals, secret bids, no premium
bidding, and numeric bid totals revealed after every deal.
[David Parlett's rules](https://www.parlettgames.uk/oricards/ninety9.html) ·
[Parlett's 1990 revision on Pagat](https://www.pagat.com/exact/99.html).

### 4 player chess, Ninety-Nine, Sniff, Bergen

- **4 player chess v8.** Export [version 7](https://buildplay.fun/games/9ec4c247-3a06-4099-a529-7912e53f31fa/versions/7) as `server.js`, `unit_tests.json`.
  Apply [four-player-chess-v7-player-repair.patch](four-player-chess-v7-player-repair.patch). Persist and enforce the acting seat in each match.
- **Ninety-Nine v2.** Export [version 1](https://buildplay.fun/games/9679551f-f640-43fe-8a08-d7a7116e4404/versions/1) as `ui.js`.
  Apply [ninety-nine-trick-v1-player-repair.patch](ninety-nine-trick-v1-player-repair.patch). Explain the three-card bid on the opening board and confirm the selected cards.
- **Sniff v8.** Export [version 7](https://buildplay.fun/games/caf68880-25a8-45b7-b109-19426ebec7b0/versions/7) as `boards.json`, `server.js`, `ui.js`, `unit_tests.json`, `viewport.json`.
  Apply [sniff-v7-player-repair.patch](sniff-v7-player-repair.patch). Display the main domino line and sniff side tiles, and move Cancel clear of the prompt.
- **Bergen v10.** Export [version 9](https://buildplay.fun/games/b78abbca-59bd-444e-8d5c-034b4432d402/versions/9) as `ui.js`.
  Apply [bergen-v9-player-repair.patch](bergen-v9-player-repair.patch). Distinguish total stock from drawable tiles, keeping the two reserves visible in the count.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Trouble Ledger v3

Export [pinned v2](https://buildplay.fun/games/356fad5b-442f-446b-a924-0832ebdc8348/versions/2)
as verbatim `server.js` and `ui.js`. Use `presentation.json` for
`declarative_ui` without `ui_code`, `translations.json` without synthesized
English, and `description.txt`, `rules.txt` and `ui_instructions.txt` for
the corresponding text fields, each with a trailing LF. Export
`unit_tests.json`, `tutorial.json` and `images.json` from the
[v2 authoring package](https://github.com/yoav-zibin/course/blob/5550c38/games/declarative/trouble_ledger.json).
Write JSON as sorted two-space UTF-8 with a trailing LF. Apply
[trouble-ledger-v2.patch](trouble-ledger-v2.patch) with `patch -p1 --fuzz=0`.
Rebuild [the package](../declarative/trouble_ledger.json) with
`python3 games/mobile_rewrites/build.py trouble_ledger`.

Trouble Ledger is BuildPlay's competitive storytelling game for two to four
players. The shared tension and reserve rules, scene goal, turn cap and
scoring are preserved. The board names the legal actions and their effects,
shows the active player and latest entry, and reports crises and final
standings. Computer players use an available reserve or ease tension when
raising would trigger a crisis. The publisher's
[Fiasco Classic](https://bullypulpitgames.com/products/fiasco-classic) and
[card-based Fiasco](https://bullypulpitgames.com/products/fiasco) identify
the storytelling games connected to the legacy search alias.

### Dreierles v2

Export [pinned v1](https://buildplay.fun/games/0f0b6cd5-d0f8-4e9a-a768-3ee097a6ba44/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`.
Export `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/108b126a6898c77bb24a18f3b9dd452eb641cc0d/games/declarative/dreierles.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[dreierles-v1.patch](dreierles-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/dreierles.json) includes this repair.

[The Steinmauern field rules](https://www.pagat.com/tarot/dreierles.html)
and the [Alte Schmiede Malsch rules](https://www.alte-schmiede-malsch.de/termine-veranstaltungen/dreierles-spiele-in-der-schmiede/)
describe the three-player Cego-deck game. BuildPlay uses a single deal,
one bidding round, a Dreier contract from the first seat after three passes,
and a win threshold of more than 105 out of 210 card points. Suit discards
below kings take priority. A declarer who runs out of suit discards can
finish the exchange with ordinary trumps. The board identifies the
contract and active player, shows the latest completed trick and its winner,
and includes the leftover blind in the defenders’ final total.

### Jotto v2

Export [pinned v1](https://buildplay.fun/games/47dbdbfc-184c-4510-bc75-a16538343524/versions/1)
as verbatim `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules` with a trailing LF. Write JSON as sorted two-space
UTF-8 with a trailing LF. Apply [jotto-v1.patch](jotto-v1.patch) with
`patch -p1 --fuzz=0`. The [authoring package](../declarative/jotto.json)
embeds [the board reducer](../declarative/jotto_ui.js) after the English
strings and a copy of the server's legal word list.

[MIT's original Jotto research](https://dspace.mit.edu/entities/publication/4064e884-9fd8-4c4f-ad7f-122aa6b6e192)
describes alternating five-letter guesses and position-independent clues.
[Duke's Jotto exercise](https://courses.cs.duke.edu/compsci101/spring13/assign/jotto/Jotto.pdf)
documents the distinct-letter variant. BuildPlay keeps its fixed English
word list and the 12-guess limit per player. The board distinguishes setup
and guessing turns, lists legal words, rejects invalid drafts before submission,
puts the latest clue first, and names both secret words at the end.

### Felli v2

Export [pinned v1](https://buildplay.fun/games/e3847aad-05a4-491a-8153-3798ded7b276/versions/1)
as verbatim `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules` with a trailing LF. Write JSON as sorted two-space
UTF-8 with a trailing LF. Apply [felli-v1.patch](felli-v1.patch) with
`patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/felli.json) with
`python3 tools/build_archived_abstract_games.py felli`.

The [Digital Ludeme Project's Felli account](https://ludii.games/data.php?gameId=366)
and [Bead.game rules](https://www.bead.game/games/traditional/felli) document
the 13-point Moroccan game. BuildPlay uses unpromoted pieces, optional
captures and chains, passes for blocked turns, and a 300-move draw cap.
The board identifies the side to move, separates step and capture targets,
shows counts, and explains blocked turns and results.

### Tower of Hanoi v2

Export [pinned v1](https://buildplay.fun/games/98a43e00-4810-4d50-8429-39644dcbb4d1/versions/1)
as verbatim `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules` with a trailing LF. Write JSON as sorted two-space
UTF-8 with a trailing LF. Apply [tower-of-hanoi-v1.patch](tower-of-hanoi-v1.patch)
with `patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/tower_of_hanoi.json) with
`python3 tools/build_archived_hanoi.py`.

BuildPlay follows the [classic three-peg rules](https://xlinux.nist.gov/dads/HTML/towersOfHanoi.html)
with a solo choice of three, four, or five disks and the right peg as the goal.
The board keeps each hit area over its peg, marks eligible sources and
destinations, and shows selection, restart confirmation, and the solved
result alongside the move count and theoretical minimum.

### Tower of Hanoi (Declarative) v2

Export [pinned v1](https://buildplay.fun/games/f56168dc-b87a-49fd-99f4-1250c3f0d80f/versions/1)
as `server.js` from `server_code` and `ui.js` from
`declarative_ui.ui_code`. Preserve JavaScript line endings. Export
`presentation.json` from the remaining `declarative_ui` fields and
`translations.json` without synthesized English. Use sorted, two-space
UTF-8 JSON and one final LF. Export `ui-instructions.txt` from
`game_ui_rules` with one final LF. Apply
[the repair](tower-of-hanoi-declarative-v1.patch) with `patch -p1 --fuzz=0`.
Use the generated `unit-tests.json` as the replacement authoring artifact.
It keeps the published schemas and includes the zero-stake win example.

Select a highlighted peg to pick up its top disk, then select a highlighted
legal destination. The board names the goal, marks the selected disk, and
reports the move count, minimum, and solved result. Restart requires
confirmation. Completing the tower on the right peg records a win and
closes the puzzle. BuildPlay offers three, four, or five disks in its
solo version of the classic three-peg puzzle.
[NIST rules](https://xlinux.nist.gov/dads/HTML/towersOfHanoi.html) ·
[Cambridge NRICH](https://nrich.maths.org/problems/tower-hanoi)

### Cluedo v2

Export [pinned v1](https://buildplay.fun/games/6621df9a-21f8-4861-975d-d28d88cdf1a4/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/54bcd8d/games/declarative/cluedo.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[cluedo-v1.patch](cluedo-v1.patch) with `patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/cluedo.json) with
`python3 tools/build_archived_investigations.py cluedo`.

The [Parker Brothers rules](https://www.hasbro.com/common/instruct/clue_%282002%29.pdf)
describe clockwise refutation and private evidence. [Hasbro’s two-player rules](https://www.hasbro.com/common/documents/dad2885d1c4311ddbd0b0800200c9a66/2BFAEC9E5056900B102C3859E9AC6332.pdf#page=5)
use four reserve cards. BuildPlay retains a full deal for two to four players,
a nine-room ring with automatic rolls, automatic refutation, elimination and
last-player-standing wins, and a 60-turn draw. The board shows legal rooms,
turn and phase, private evidence, and the final solution. Other viewers cannot
see unfinished picks.

### Cluedo v3

Export `ui.js` from [pinned v2](https://buildplay.fun/games/6621df9a-21f8-4861-975d-d28d88cdf1a4/versions/2).
Apply [cluedo-v2.patch](cluedo-v2.patch) with `patch -p1 --fuzz=0`.
Room and choice artwork is inert so the labeled targets receive taps.

### Trente et Quarante v2

Export [pinned v1](https://buildplay.fun/games/af5cdc68-ca1e-4349-97c0-97d5cf79ab35/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without English, `description.txt` from `description`,
`rules.txt` from `game_logic_rules`, `ui_instructions.txt` from `game_ui_rules`,
and `tutorial.json` as an object with `html` and `text` from `tutorial_html`
and `tutorial_text`. Use sorted two-space UTF-8 JSON and one final LF per
file. Apply [trente-et-quarante-v1.patch](trente-et-quarante-v1.patch)
with `patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/trente_et_quarante.json) with
`python3 tools/build_archived_card_tables.py trente_et_quarante`.

[Casino de Monte-Carlo’s rules](https://asset.montecarlosbm.com/2018-09/rules-of-game-30-et-40-EN.pdf#page=3)
and [France’s Article 54](https://www.legifrance.gouv.fr/loda/article_lc/LEGIARTI000006573050)
use the Black row’s first card to settle Couleur and Inverse. BuildPlay
plays one deal for 2–5 players, with a single two-chip virtual wager per
player and immediate half-stake settlement at 31–31. The board shows whose
bet is due, the recorded wagers, the row totals, the deciding card and each
player’s net chip change.

### Dreiertarock v2

Export [pinned v1](https://buildplay.fun/games/e3ef73dd-34e5-4b7f-9260-7150554be03d/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`.
Export `unit_tests.json` from the v1
[authoring package](https://github.com/yoav-zibin/course/blob/108b126/games/declarative/dreiertarock.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[dreiertarock-v1.patch](dreiertarock-v1.patch) with `patch -p1`.

For v3, use `presentation.json` and `translations.json` from
[pinned v2](https://buildplay.fun/games/e3ef73dd-34e5-4b7f-9260-7150554be03d/versions/2)
and apply [dreiertarock-v2.patch](dreiertarock-v2.patch). V3 restores the
localized declarer-win label. The current
[authoring package](../declarative/dreiertarock.json) includes both repairs.

[The 54-card rules summarized from Mayr and Sedlaczek](https://en.wikipedia.org/wiki/Dreiertarock#Rules)
describe Austrian Dreiertarock's auction, play, and scoring.
[Piatnik's Tarock overview](https://www.piatnik.com/ueber-uns/magazin/die-abwechslungsreichen-spielvarianten-des-tarock)
identifies Sküs as the highest trump. BuildPlay keeps one deal, a single round
of bidding, a blind exchange of zero to three cards, and integer scoring in
thirds of a traditional card point. The table shows the bid/exchange choices,
discard progress, current player, point target, last trick and its winner, and
the defenders' result. Red-suit pip labels now match Tarock ranks.

### Doom: The Board Game v2

Export [pinned v1](https://buildplay.fun/games/c5916642-edaa-4cbd-8c5d-bb6282dc6803/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/1184da1/games/declarative/doom_the_board_game.json).
Write the JavaScript strings verbatim. Use sorted two-space UTF-8 JSON
and one final LF for JSON and text files. Apply
[doom-the-board-game-v1.patch](doom-the-board-game-v1.patch) with
`patch -p1 --fuzz=0`. The [authoring package](../declarative/doom_the_board_game.json)
embeds the localization table before the [board reducer](../declarative/doom_the_board_game_ui.js).

BuildPlay's 2–3-player cooperative variant uses a shared health pool, an
automatic threat strike, a 12-progress target and an eight-round limit.
The [2004 rulebook](https://images-cdn.fantasyflightgames.com/ffg_content/Doom/doomrules.pdf#page=4)
and [2016 Learn to Play guide](https://images-cdn.fantasyflightgames.com/filer_public/9b/97/9b97bebd-2951-42b9-bf7b-fa89f254edc7/zx01_learn_to_play_engcompressed.pdf#page=2)
describe editions with a human invader. The portal board shows the current
player, action effects, shared meters, the last action and any immediate
strike, and the reason the mission ended. Health stops at zero, and defeat
shows the round that just ended.

### Bar Dice v2

Export [pinned v1](https://buildplay.fun/games/9c691eb7-51cb-4050-9399-7ce6550973b1/versions/1)
as `ui.js` and `presentation.json` with the remaining declarative UI fields.
Export `translations.json` without synthesized English. Use sorted two-space
UTF-8 JSON and one final LF per file. Apply
[bar-dice-v1.patch](bar-dice-v1.patch) with `patch -p1`. Regenerate the
[authoring package](../declarative/bar_dice.json) with
`python3 tools/build_archived_tabletops.py bar_dice`.

[Layman Brewing’s house rules](https://laymanbrewing.com/layman-brewing-bar-dice-rules/)
describe wild aces, scoring by count and face, and when dice can be kept.
[WUWM’s Milwaukee reporting](https://www.wuwm.com/regional/2016-11-04/south-side-of-milwaukee-your-bar-dice-rules-arent-wrong-just-different)
documents variation in the number of rolls. BuildPlay uses a single round
with up to three rolls per player, optional banking after the first roll,
and a draw for tied high scores. The board displays the current hand value,
shows which dice will be kept, and fits the full ten-seat scoreboard.

### Bar Dice v3

Apply [bar-dice-v2.patch](bar-dice-v2.patch) to `ui.js` exported from
[pinned v2](https://buildplay.fun/games/9c691eb7-51cb-4050-9399-7ce6550973b1/versions/2).
Only the labeled keep and release targets offer taps on the board.

### Bar Dice v4

Apply [bar-dice-v3.patch](bar-dice-v3.patch) to `ui.js` and
`translations.json` exported from
[pinned v3](https://buildplay.fun/games/9c691eb7-51cb-4050-9399-7ce6550973b1/versions/3).
Shorter names and localized prompts fit the narrow table.

### Lost Cities v2

Export [pinned v1](https://buildplay.fun/games/b45ff4c0-de2e-46d4-ac7a-53ae45e35de7/versions/1)
as `ui.js`, `presentation.json` with the other declarative UI fields,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Use sorted two-space UTF-8 JSON and one final LF per
file. Apply [lost-cities-v1.patch](lost-cities-v1.patch) with `patch -p1`.
Regenerate the [authoring package](../declarative/lost_cities.json) with
`python3 tools/build_archived_expeditions.py lost_cities`.

The table guides players from hand selection to a legal destination and
then to a legal draw. It shows each player's total and the completed round
scores. BuildPlay uses the classic two-player, five-expedition, three-round
game and retains the previous starter when the cumulative scores are tied.
[Thames & Kosmos rulebook](https://cdn.shopify.com/s/files/1/0104/6331/3977/files/691821_LC_Card_Game.pdf?v=1780594003)

### Ghost, Anagrams, Dordle, Shiritori, Lingo

- **Ghost v3.** Export [version 2](https://buildplay.fun/games/1327b91b-4d8d-4b16-9648-4b399fb60da8/versions/2) as `server.js`.
  Apply [ghost-v2-player-repair.patch](ghost-v2-player-repair.patch). Include SOUGH and its inflections in the dictionary, and decode only the relevant initial-letter bucket.
- **Anagrams v2.** Export [version 1](https://buildplay.fun/games/803d10a8-be41-4d08-a70b-ea14c355fae3/versions/1) as `server.js`.
  Apply [anagrams-v1-player-repair.patch](anagrams-v1-player-repair.patch). Use the [English Speller Database](https://wordlist.aspell.net/) to accept more words made from the shared rack. The license is included.
- **Dordle v2.** Export [version 1](https://buildplay.fun/games/8a4d1761-2f39-43d9-ae9d-43ef77c0d73a/versions/1) as `server.js`.
  Apply [dordle-v1-player-repair.patch](dordle-v1-player-repair.patch). Use the [English Speller Database](https://wordlist.aspell.net/) to expand legal guesses without changing the answer or computer pools. The license is included.
- **Shiritori v2.** Export [version 1](https://buildplay.fun/games/0d8c5c97-68e7-4fe3-b7fc-ba308820435a/versions/1) as `server.js`, `ui.js`, `unit_tests.json`.
  Apply [shiritori-v1-player-repair.patch](shiritori-v1-player-repair.patch). Keep suggestions visible while typing and accept more kana chains, including safe continuations at ず.
- **Lingo v2.** Export [version 1](https://buildplay.fun/games/2b153861-650a-4c26-af5c-36d5efcfe27d/versions/1) as `strings.json`, `translations.json`, `ui.js`.
  Apply [lingo-v1-player-repair.patch](lingo-v1-player-repair.patch). Show the latest ball and the number of marked squares on each card.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Lingo v3

Export [pinned v2](https://buildplay.fun/games/2b153861-650a-4c26-af5c-36d5efcfe27d/versions/2) as
`server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
`presentation.json` from the rest of `declarative_ui`, and
`ui_instructions.txt` from `game_ui_rules`. Export `translations.json`
from `translations` with the generated English bundle omitted. Use sorted
two-space UTF-8 JSON and one final LF per file. Apply
[the v3 repair](lingo-v2.patch) with `patch -p1 --fuzz=0`.

Keep BuildPlay's untimed, ten-word adaptation of the 2002–07 Game Show
Network format. The board shows the current phase, named turn, letter
feedback, both scores, and the latest ball and card replacement. The Guess
button previews the exact word it will send. A wild ball now removes the
numbered ball for the square it marks from the hopper.
[2002 format coverage](https://www.c21media.net/news/game-show-network-commissions-more-lingo/) ·
[2002–07 scoring and draw rules](https://www.illustriousgameshowpage.com/lingo.html#RULES)

### Dordle v3

Export [pinned v2](https://buildplay.fun/games/8a4d1761-2f39-43d9-ae9d-43ef77c0d73a/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_logic_rules` as
`rules.txt` and `game_ui_rules` as `ui-instructions.txt`, each with a final LF.
Use sorted two-space UTF-8 JSON with
a final LF and preserve JavaScript line endings. Apply
[the repair](dordle-v2-player-repair.patch) with `patch -p1 --fuzz=0`, then
restore `ui.js` to `declarative_ui.ui_code`. Rebuild the authoring package's
embedded reducer with `python3 tools/build_archived_guess_games.py dordle`.

The compact board identifies both words, explains duplicate-aware clues, and
keeps solved words visible in the headings. Invalid input gets a specific
explanation, and the result credits the player who found the second word.
BuildPlay uses a fresh puzzle per match, with one to four players and seven
guesses per player. The rules explain the solo loss and multiplayer draw
when guesses run out. [Original game by zaratustra](https://zaratustra.itch.io/dordle).

### Shiritori v3

Export [pinned v2](https://buildplay.fun/games/0d8c5c97-68e7-4fe3-b7fc-ba308820435a/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Obtain `unit_tests.json`
by applying the v2 repair to the v1 authoring examples. Use sorted two-space
UTF-8 JSON with a final LF and preserve the JavaScript line endings. Apply
[shiritori-v2-player-repair.patch](shiritori-v2-player-repair.patch) with
`patch -p1 --fuzz=0`. The complete package is in
[`games/declarative/shiritori.json`](../declarative/shiritori.json).

The board names the active player and shows the required kana, entry feedback
and the last action, including elimination by pass or a word ending in ん.
BuildPlay uses a fixed hiragana word list and a 2–10-player elimination format.
The surviving players keep the same required kana after an elimination.
[Traditional Japanese word-chain rules](https://www.scitepress.org/Papers/2004/11389/11389.pdf#page=1)

### Azul

- **Azul v5.** Export [pinned v4](https://buildplay.fun/games/881012c7-c713-4dba-a617-0f7d9b82a48f/versions/4)
  as `server.js`, `ui.js`, `presentation.json` without `ui_code`, authored
  `translations.json` without synthesized English, `rules.txt`, and
  `ui_instructions.txt`. Export the retained v4 import examples and schemas
  as `unit_tests.json`. Use sorted two-space UTF-8 JSON and a final LF on
  every file. Apply [the repair](azul-v4-draft-scoring.patch) with
  `patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
  The board keeps the current turn, draft fit and overflow, floor penalties,
  recent take and final scores visible. Crossings score both connected runs.
  A full floor leaves the starting marker off the penalty strip and the
  first center drafter still opens the next round. Shared victories and free
  games report explicit winners. BuildPlay uses the standard colored wall
  for 2–4 players. [Plan B Games rulebook](https://cdn.svc.asmodee.net/production-unboxnowcom/uploads/2022/04/en-azul-rules.pdf)

- **Azul v4.** Export [version 3](https://buildplay.fun/games/881012c7-c713-4dba-a617-0f7d9b82a48f/versions/3) as `piece_types.json`, `ui.js`, `viewport.json`.
  Apply [azul-v3-player-repair.patch](azul-v3-player-repair.patch). Keep tile colors and marks readable in factories and on empty wall guides.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Dobutsu Shogi

- **Dobutsu Shogi v5.** Export [version 4](https://buildplay.fun/games/2c52e88d-f9e7-4210-bb35-233c9d08ef64/versions/4) as `strings.json`, `translations.json`, `ui.js`.
  Apply [dobutsu-shogi-v4-player-repair.patch](dobutsu-shogi-v4-player-repair.patch). Show animals and let players switch or deselect a piece before committing a move.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Call Bridge, Azul, Three-card Monte, Blokus

- **Call Bridge v11.** Export [version 10](https://buildplay.fun/games/9bfbf1d3-1138-44e6-a937-7bf7dc281bbf/versions/10) as `server.js`, `strings.json`, `translations.json`, `ui.js`, `unit_tests.json`.
  Apply [call-bridge-v10-player-repair.patch](call-bridge-v10-player-repair.patch). Retain and review all completed tricks.
- **Azul v3.** Export [version 2](https://buildplay.fun/games/881012c7-c713-4dba-a617-0f7d9b82a48f/versions/2) as `strings.json`, `translations.json`, `ui.js`.
  Apply [azul-v2-player-repair.patch](azul-v2-player-repair.patch). Show selected group counts, filled wall tiles, and read-only opponent boards.
- **Three-card Monte v3.** Export [version 2](https://buildplay.fun/games/f135e20e-5a32-4eb7-91a6-a7e2e3a55801/versions/2) as `strings.json`, `translations.json`, `ui.js`.
  Apply [three-card-monte-v2-player-repair.patch](three-card-monte-v2-player-repair.patch). Use one visible stake selection for card taps and toolbar bets.
- **Blokus v2.** Export [version 1](https://buildplay.fun/games/8f653dbc-f7db-4780-9336-326666101847/versions/1) as `server.js`, `ui.js`, `unit_tests.json`.
  Apply [blokus-v1-player-repair.patch](blokus-v1-player-repair.patch). Allow passing only when the active player has no legal placement.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Blokus v3

Export the assigned game's [pinned v2](https://buildplay.fun/games/8f653dbc-f7db-4780-9336-326666101847/versions/2).
Write its server and reducer to `server.js` and `ui.js`. Export the rest of
`declarative_ui` to `presentation.json`, the stored fixtures to
`unit_tests.json`, the tutorial to `tutorial.json`, and the seven authored
translations to `translations.json`. Export the description, rules and UI
instructions to `description.txt`, `rules.txt`, and `ui_instructions.txt`.
Use sorted two-space UTF-8 JSON and a final LF. Apply
[the repair](blokus-v2-player-repair.patch) with `patch -p1 --fuzz=0`
and restore those fields to the import package.

The shape tray lights up playable pieces and opens a legal orientation.
Marked corners and placement targets guide the opening and later turns.
The board shows the active player, the latest placement or pass, each
player's score and the final result. Blokus retains the advanced scoring
from [Mattel's rules](https://service.mattel.com/instruction_sheets/X3128-ENG.pdf)
and the BuildPlay two-player option to play either owned color each turn.
A pass must contain only the pass flag and is legal only when both owned
colors are blocked in two-player play.

### Three-card Monte v4

Export [version 3](https://buildplay.fun/games/f135e20e-5a32-4eb7-91a6-a7e2e3a55801/versions/3)
as `ui.js` (normalize line endings), `strings.json`, `translations.json`
(exclude synthesized English), `layout.json` (the declarative package's
`boards`, `piece_types`, and `viewport`), and `ui_instructions.txt` (the public
`game_ui_rules`). Use sorted two-space UTF-8 JSON and one trailing newline per
file. Apply [three-card-monte-v3-player-repair.patch](three-card-monte-v3-player-repair.patch)
with `patch -p1`. Align the starting and betting rows, present the swaps in
order, keep stake selection and bet actions consistent, and reveal the final
cards with the winner or draw and final chip counts.

### Hazard v2

Export [pinned v1](https://buildplay.fun/games/48ab0f18-765a-46df-8741-8fc991a7ec81/versions/1)
as `server.js` and `ui.js`, with the other declarative fields in
`presentation.json`. Put the description, rules, UI instructions, and tutorial in
`text.json`. Export `translations.json` without synthesized English and
take `unit_tests.json` from the original authoring package. Use sorted
two-space UTF-8 JSON and LF endings with final newlines. Apply
[hazard-v1.patch](hazard-v1.patch) with `patch -p1` and reassemble with the
original import fields.

The [Hazard package](../declarative/hazard.json) follows the chosen-main
roll table described by [Gold Cup Games](https://www.goldcup.games/hazard/)
and the [ninth-edition Encyclopædia Britannica](https://en.wikisource.org/wiki/Page:Encyclop%C3%A6dia_Britannica,_Ninth_Edition,_v._11.djvu/581).
BuildPlay plays eight trials for points, passes the dice after three
consecutive losses, and treats 4–4 as a draw. The new board shows the caster,
phase targets, latest dice and point recipient. Main selections accept either
JSON field order, and a completed match stays on trial eight.

### Parqués v2

Export [pinned v1](https://buildplay.fun/games/a76fe60e-03b3-4482-a73a-08e5e8e80305/versions/1)
as `server.js` and `ui.js`, with the other declarative UI fields in
`presentation.json`. Export `translations.json` without synthesized English
and `text.json` with `rules` and `ui_instructions`. Take `unit_tests.json`
from the original authoring package. Use sorted two-space UTF-8 JSON and LF
endings with final newlines. Apply [parques-v1.patch](parques-v1.patch) with
`patch -p1` and reassemble with the original import fields.

The repair uses the existing short two-pawn rules from the
[Parqués package](../declarative/parques.json). It marks legal destinations
and safe starts, labels jail and home, retains roll and capture feedback, and
shows the score when the 64-turn limit ends the game. Terminal moves discard
unused dice. For comparison, see the [IDRD tournament rules](https://www.idrd.gov.co/sites/default/files/documentos/deportes/torneos/reglamento-parques-juegos-por-la-diversidad-2023.pdf)
and the [Confa tournament rules](https://confa.co/wp-content/uploads/2025/05/Parques-2025-Reglamento-OK.pdf).

### Player report repairs

- **Oicho-Kabu v2.** Export [version 1](https://buildplay.fun/games/0dc18390-231c-40cf-90e3-4703bd0d0be6/versions/1) as `server.js`, `ui.js`, `unit_tests.json`.
  Apply [oicho-kabu-v1-player-repair.patch](oicho-kabu-v1-player-repair.patch). Hide the player’s cards and total until reveal.
- **Oicho-Kabu v3.** Export [version 2](https://buildplay.fun/games/0dc18390-231c-40cf-90e3-4703bd0d0be6/versions/2) as `ui.js`, the remaining declarative fields as `presentation.json`, the translations without synthesized English as `translations.json`, and the UI instructions as `ui_instructions.txt`.
  Use sorted two-space UTF-8 JSON and LF endings with final newlines. Apply [oicho-kabu-v2-player-repair.patch](oicho-kabu-v2-player-repair.patch) with `patch -p1`. The revised table identifies the active seat, explains forced actions, and shows the round result and each seat’s score.
- **Oicho-Kabu v4.** Export `ui.js` from [version 3](https://buildplay.fun/games/0dc18390-231c-40cf-90e3-4703bd0d0be6/versions/3) and apply [oicho-kabu-v3-player-repair.patch](oicho-kabu-v3-player-repair.patch) with `patch -p1`. Cards are read-only and the action buttons handle all gameplay input.
- **Dots v8.** Export [version 7](https://buildplay.fun/games/9dc613de-a407-4699-9500-6bc1c1c88554/versions/7) as `server.js`, `unit_tests.json`.
  Apply [dots-v7-player-repair.patch](dots-v7-player-repair.patch). Track and enforce game-level turn ownership.
- **Carcassonne: The River v5.** Export [version 4](https://buildplay.fun/games/7490fc55-5f88-4c05-ac55-f976b024555b/versions/4) as `server.js`, `unit_tests.json`.
  Apply [carcassonne-the-river-v4-player-repair.patch](carcassonne-the-river-v4-player-repair.patch). Track and enforce game-level turn ownership.
- **Carcassonne: The River v6.** Export `server_code` from [pinned v5](https://buildplay.fun/games/7490fc55-5f88-4c05-ac55-f976b024555b/versions/5) as `server.js`.
  Apply [the shuffle repair](carcassonne-the-river-v5-shuffle.patch) with `patch -p1 --fuzz=0`. The opening deck uses the match random stream with the same tile inventory.
- **Go Fish (Alternate Edition) v7.** Export [version 6](https://buildplay.fun/games/6d9d0269-1e83-4d38-9529-6735e6eb1919/versions/6) as `server.js`, `unit_tests.json`.
  Apply [go-fish-alternate-edition-v6-player-repair.patch](go-fish-alternate-edition-v6-player-repair.patch). Track and enforce game-level turn ownership.
- **Laser Reflection v3.** Export [version 2](https://buildplay.fun/games/98088c5e-94f1-4509-b591-e49ab5811b2b/versions/2) as `server.js`, `unit_tests.json`.
  Apply [laser-reflection-v2-player-repair.patch](laser-reflection-v2-player-repair.patch). Track and enforce game-level turn ownership.
- **Fresco v3.** Export [version 2](https://buildplay.fun/games/43ea2734-dec0-4999-816c-27166948f01c/versions/2) as `server.js`.
  Apply [fresco-v2-player-repair.patch](fresco-v2-player-repair.patch). Use the same planning order in turns, views, and move validation.
- **Wordle v2.** Export [version 1](https://buildplay.fun/games/76a30abd-00f7-4deb-8881-06b6fc6e5e29/versions/1) as `server.js`.
  Apply [wordle-v1-player-repair.patch](wordle-v1-player-repair.patch). Expand accepted guesses using the [English Speller Database](https://wordlist.aspell.net/). The source notice is included in the patch.
- **Six-Card Golf v9.** Export [version 8](https://buildplay.fun/games/916e927b-0e8a-4831-b248-6a2a91208370/versions/8) as `server.js`.
  Apply [six-card-golf-v8-player-repair.patch](six-card-golf-v8-player-repair.patch). Begin the final-turn sequence when the stock runs out.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Six-Card Golf v10

Export the [pinned v9](https://buildplay.fun/games/916e927b-0e8a-4831-b248-6a2a91208370/versions/9) rules as `server.js` and apply
[the repair](six-card-golf-v9-public-discard.patch) with `patch -p1 --fuzz=0`.
Cards taken from the face-up discard pile remain face-up while the player
chooses where to put them. Only the drawing player can see the rank and suit
of a card taken from the face-down stock.
[Bicycle's Six-Card Golf rules](https://lb.bicyclecards.com/how-to-play/six-card-golf).

### Balut v9, Shut the Box v13, and Three-card Monte v2

- Export [version 8](https://buildplay.fun/games/42bd63dd-baad-43b8-a354-c6d9b5d2e0be/versions/8) as `piece_types.json`, `ui.js`.
  Apply [balut-v8-player-repair.patch](balut-v8-player-repair.patch). Separate Roll and Reroll from the fifth die.
- Export [version 12](https://buildplay.fun/games/6f5251ee-c77b-4273-9c96-3768895698ee/versions/12) as `boards.json`, `ui.js`, `viewport.json`.
  Apply [shut-the-box-v12-player-repair.patch](shut-the-box-v12-player-repair.patch). Give instructions a clear band below the player panel.
- Export [version 1](https://buildplay.fun/games/f135e20e-5a32-4eb7-91a6-a7e2e3a55801/versions/1) as `server.js`.
  Apply [three-card-monte-v1-player-repair.patch](three-card-monte-v1-player-repair.patch). Report the final win or draw independently of payouts.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

### Vira v2

Export the presentation from [pinned v1](https://buildplay.fun/games/7b62b628-83fe-4af2-a34d-6260697af804/versions/1)
as `ui.js` and `presentation.json` without `ui_code` or `assets`.
Export `translations.json` from the authoring package, omitting synthesized
English. Use LF endings, sorted two-space UTF-8 JSON, and final newlines.
Apply [vira-v1.patch](vira-v1.patch) with `patch -p1`, then reassemble with
the original assets and other import fields. The checked-in
[Vira package](../declarative/vira.json) combines the English strings with
[the authored reducer](../declarative/vira_ui.js).

[Stockholms Wirasällskap’s rules](https://www.brusdata.se/Vira/spelregler.htm)
and [bid table](https://www.brusdata.se/Vira/Budtab.htm) describe the 40
contracts, three active seats per deal, and settlement. BuildPlay uses
explicit numbered bids and a single dealer circuit. The table shows bid
commitments and goals, who is acting or sitting out, card selection and
follow-suit cues, the last trick winner, and the most recent deal result.

### Patolli v11, Riichi Mahjong v14, Hong Kong Mahjong v15, and Biriba v2

- Export [version 10](https://buildplay.fun/games/b3ed58bc-d084-409d-b8d7-1a8a905fd222/versions/10) as `server.js`.
  Apply [patolli-v10-rules.patch](patolli-v10-rules.patch). Randomize the opening toss using the match seed.
- Export [version 13](https://buildplay.fun/games/e370e114-3822-4aa3-b760-f84b89f651f5/versions/13) as `server.js`.
  Apply [riichi-mahjong-v13-rules.patch](riichi-mahjong-v13-rules.patch). Use the correct tile wall, dora and fu, and prioritize winning claims.
- Export [version 14](https://buildplay.fun/games/db333716-cdc9-442f-aa4d-6e2f3899ffbd/versions/14) as `server.js` and `unit_tests.json`.
  Apply [hong-kong-mahjong-v14-rules.patch](hong-kong-mahjong-v14-rules.patch). Prioritize claims and complete four hands.
- Export [version 1](https://buildplay.fun/games/0724bf6d-aa80-4dcb-a94d-c1492c9476c4/versions/1) as `server.js` and `unit_tests.json`.
  Apply [biriba-v1-rules.patch](biriba-v1-rules.patch). Keep a finished draw terminal.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply
each patch with `patch -p1` in its own export directory.

### Continental Rummy v2

Export [pinned v1](https://buildplay.fun/games/afe65585-b7ec-4943-bce8-607fe6505a4a/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `unit-tests.json`
from the authoring package. Use LF endings, sorted two-space UTF-8 JSON,
and final newlines. Apply [continental-rummy-v1.patch](continental-rummy-v1.patch)
with `patch -p1` and reassemble with the remaining import fields.
Regenerate the checked-in presentation with
`python3 tools/build_archived_rummy_games.py continental_rummy`.

[Continental Online](https://www.continental.org.es/docs/rules.pdf) documents
the opening two-trio contract, and [Pagat](https://www.pagat.com/rummy/ctrummy.html)
describes waiting until a later turn to lay off. BuildPlay keeps its one-hand,
3–5-player variant with eleven starting cards, a two-set opening, and the
first player to empty their hand winning. The repair enforces the waiting
turn, centers card taps, and shows the available draws, opening progress,
active seat, and result.

For v3, export `ui.js` from
[pinned v2](https://buildplay.fun/games/afe65585-b7ec-4943-bce8-607fe6505a4a/versions/2)
and apply [continental-rummy-v2.patch](continental-rummy-v2.patch) with
`patch -p1`. The discard pile accepts the selected card directly, and a
single-card selection can switch to another discard candidate.

### Continental Rummy v4

Export `server.js` and `unit_tests.json` from
[pinned v3](https://buildplay.fun/games/afe65585-b7ec-4943-bce8-607fe6505a4a/versions/3).
Use LF endings, sorted two-space UTF-8 JSON, and final newlines. Apply
[continental-rummy-v3-terminal-draw.patch](continental-rummy-v3-terminal-draw.patch)
with `patch -p1`. The rules record when a game ends in a draw, reject any
subsequent move, and give every player an empty move list after the draw.

### King v3

Export [pinned v2](https://buildplay.fun/games/0c3d86cf-230b-49fc-990e-682faf68448c/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code` or `assets`,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules`. Export the approved examples and schemas as
`unit-tests.json`. Use sorted two-space UTF-8 JSON and final newlines.
Apply [king-v2.patch](king-v2.patch) with `patch -p1` and reassemble with
the original card artwork and import fields. To regenerate `ui.js`, prefix
[king_ui.js](../declarative/king_ui.js) with `const WORDS = ...;` using the
updated English presentation strings as sorted JSON and a blank line.

[Wei-Hwa Huang's Rıfkı rules](https://www.pagat.com/compendium/rifki.html)
and [the cardgames.zone rules](https://www.cardgames.zone/en/spiel/king)
document the six penalty contracts and the positive trump contract. BuildPlay
keeps its eight-deal version with rotating dealer, six single-use penalties,
two uses of Trumps, and free discard when void in the led suit. The repair
offers one Trumps button while preserving both uses, reports the result in
free play, highlights legal cards, and keeps the last completed trick and
deal scores visible.

### Tablanette v2

Export [pinned v1](https://buildplay.fun/games/e1a59d5f-1461-4ad9-86f9-098c16f91c8e/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules`. Export the original approved examples and schemas as
`unit_tests.json`. Use sorted two-space UTF-8 JSON and final newlines.
Apply [tablanette-v1.patch](tablanette-v1.patch) with `patch -p1` and reassemble
with the other original import fields. Regenerate the checked-in presentation
with `python3 tools/build_archived_pile_games.py tablanette`.

[Parlett's rules](https://rexresearch1.com/CardGamesLibrary/PenguinBookCardGames.pdf#page=573)
describe the historical jack sweep and club-jack scoring. BuildPlay plays one
deal with automatic captures, and the repair keeps its capture and scoring
rules. It centers card targets and displays prospective captures, last-play
feedback, and running and final scores.

### Buraco v2

Export [pinned v1](https://buildplay.fun/games/29b0a27f-bb27-458e-8a2a-e25fd04a907b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Use sorted two-space UTF-8 JSON and final newlines.
Apply [buraco-v1.patch](buraco-v1.patch) with `patch -p1` and reassemble
with the original import fields. Regenerate the checked-in presentation with
`python3 tools/build_archived_meld_projects.py`.

[Copag's rules](https://www.copagloja.com.br/regras-jogos/buraco) and
[Pagat's variant guide](https://www.pagat.com/rummy/buraco.html) document
partnerships, open discards, reserve pots, and the natural suited two.
BuildPlay retains its U.S.-style high-rank sets, opening minimums, scoring
and three-deal cap. The repair pages through the open discard pile and both
teams' melds, shows the active seat and deal scores, enforces the opening
minimum in the staging controls, and lets the computer use natural twos.

### Boku v2 and v3

Export [pinned v1](https://buildplay.fun/games/cbf6eaff-5899-4552-959c-09f1ca70e443/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Save `description` as `description.txt` and
`game_ui_rules` as `ui-instructions.txt`. Use LF endings, sorted
two-space UTF-8 JSON and final newlines. Apply [boku-v1.patch](boku-v1.patch)
with `patch -p1` and retain the other authoring fields from the catalog.
Regenerate the [authored UI](../declarative/boku_ui.js) with
`python3 tools/build_archived_stone_games.py boku`.

[Rob Nelson’s credited rules summary](https://jpneto.github.io/world_abstract_games/boku.htm)
and [Rules of Bōku](https://boku.bandoodle.co.uk/rules.html) describe five or
more in a row, one marble removed per sandwich move, and the one-turn
refill restriction. The repair centers tap areas, identifies the actor
and legal actions, marks captures and the winning line, and shows a draw
only when the game reports one. BuildPlay retains its 36-marble supply,
simultaneous-win precedence, and 200-action draw cap.

For v3, export `ui.js` from
[pinned v2](https://buildplay.fun/games/cbf6eaff-5899-4552-959c-09f1ca70e443/versions/2)
and apply [boku-v2.patch](boku-v2.patch). Board artwork and seat markers
are passive so the legal destinations handle taps.

### Pinochle v2 and v3

Export [pinned v1](https://buildplay.fun/games/b3e41b89-4c88-4a50-829e-17a84b658284/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `text.json` with
`rules` from `game_logic_rules` and `tutorial` with `html` and `text`.
Use LF endings, sorted two-space UTF-8 JSON and a final newline. Apply
[pinochle-v1.patch](pinochle-v1.patch) with `patch -p1` and reassemble with
the original authoring fields from the catalog package.

The [Pagat partnership rules](https://www.pagat.com/marriage/pinmain.html)
and [CardGames.io rules](https://msstart.cardgames.io/pinochle/how-to-play-pinochle/)
give first lead to the high bidder. BuildPlay keeps its single-hand,
four-player variant with bids from 100 to 240, no meld or exchange, an
all-pass draw, and 250 available trick points. The board groups partners,
shows contract progress and trick results, and fits legal bids and both
rows of cards onto the table.

For v3, export `ui.js` and `presentation.json` from
[pinned v2](https://buildplay.fun/games/b3e41b89-4c88-4a50-829e-17a84b658284/versions/2)
using the same format and apply [pinochle-v2.patch](pinochle-v2.patch).
Actionable cards and auction choices receive tap events directly, while
decorative pieces are inert.

### Nine Men's Morris v5

Export [pinned v4](https://buildplay.fun/games/981859e6-a0e8-48e2-9814-bcbe0ca3806f/versions/4)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`examples.json` from the authoring `unit_tests`, and `translations.json`
without synthesized English. Use LF endings, sorted two-space UTF-8 JSON,
and one trailing newline per file. Apply
[nine-mens-morris-v4.patch](nine-mens-morris-v4.patch) with `patch -p1`.
Reassemble with the original import fields.

The [Little Golem rules](https://docs.littlegolem.net/games/morris/) and
[FlyOrDie rules](https://www.flyordie.com/mill/rules) describe the 24-point
board, placement before movement, flying at three pieces, and protected
mills. BuildPlay keeps one capture per turn, a 100-quiet-turn draw after
placement, and a 600-turn total cap. The quiet count starts after placement
and a blockade wins at the limit. Larger points and pieces clarify legal
actions, a mill previews before the capture is committed, and markers show
the last move and captured point.

### Casino Hold’em v3

Export [pinned v2](https://buildplay.fun/games/d3112588-d856-4862-ac1b-59502af7bddc/versions/2)
and its authoring package as `server.js` and `ui.js` with LF endings,
`presentation.json` without `ui_code` or `assets`, `translations.json`
without synthesized English, `examples.json` from `unit_tests`, and
`text.json` with `rules`, `ui_instructions` and `tutorial`. Use sorted,
two-space UTF-8 JSON and final newlines. Apply
[casino-holdem-v2.patch](casino-holdem-v2.patch) with `patch -p1`.
Reassemble with the original card assets and import fields.

The [Nevada Gaming Control Board rules](https://www.gaming.nv.gov/siteassets/content/divisions/enforcement/rules-of-play/Casino_Hold_em_Rules_of_Play.pdf)
and [BGaming rules](https://bgaming.com/wp-content/uploads/2025/06/63ea4c361e23db5a48cd0d90_Rules-Casino-Holdem-1.pdf)
describe the flop decision, reveal and dealer qualification. BuildPlay
keeps its two-to-six-seat, five-hand chip match, automatic 5-chip ante,
10-chip call and 20:1 straight-flush payout including a royal flush.
The repair shows Call and Fold costs, the active seat, the previous
decision, chip changes and the dealer result. When all seats fold, the
flop remains the only shared cards revealed. The server reports the
winner or draw from the chip standings, including in free play.

### Gwyddbwyll v2 and v3

Export [pinned v1][gwyddbwyll-v1] as `ui.js`, `presentation.json` without
`ui_code`, `translations.json` without synthesized English, `description.txt`,
`rules.txt` from `game_logic_rules`, and `ui_instructions.txt` from
`game_ui_rules`. Use sorted two-space UTF-8 JSON with a trailing newline.
Apply [gwyddbwyll-v1.patch](gwyddbwyll-v1.patch) with `patch -p1`, or run
`python3 tools/build_archived_tafl_games.py gwyddbwyll` to regenerate the
authored presentation.

BuildPlay uses [Nielsen’s 7×7 Brandub reconstruction][gwyddbwyll-brandub],
with a 300-move draw cap. Legal pieces have rings, tap and drag destinations
are centered on the marked squares, and the board identifies the active side,
last move, and reason for the result.

For v3, export the reducer from [pinned v2][gwyddbwyll-v2] as `ui.js` and
apply [gwyddbwyll-v2.patch](gwyddbwyll-v2.patch). Decorative markers and
pieces without legal moves are inert.

[gwyddbwyll-v2]: https://buildplay.fun/games/572d75d8-769a-4f97-8d95-2bb2b6796af0/versions/2
[gwyddbwyll-v1]: https://buildplay.fun/games/572d75d8-769a-4f97-8d95-2bb2b6796af0/versions/1
[gwyddbwyll-brandub]: https://ludii.games/variantDetails.php?keyword=Brandub&variant=579

### Four Seasons Commons v3

Export [pinned v2][four-seasons-commons-v2] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `ui_instructions.txt`, and
`translations.json` without synthesized English. Take `unit_tests.json` from
the [v2 source package][four-seasons-commons-v2-source]. Write sorted two-space
UTF-8 JSON and one trailing newline per file. Apply
[four-seasons-commons-v2.patch](four-seasons-commons-v2.patch) with `patch -p1`,
or regenerate the authored package with
`python3 games/mobile_rewrites/build.py four_seasons_commons`.

BuildPlay’s original game uses a shared 3×3 board for two to four players.
The active project cycles through garden, pond, and workshop. Legal plots now
show their point values, and the board identifies the active player, last
action, and final result. Adding water at seven now reaches the eight-unit cap.

[four-seasons-commons-v2]: https://buildplay.fun/games/c854ea2d-1a36-4eac-8a90-42ed3ea17711/versions/2
[four-seasons-commons-v2-source]: https://github.com/yoav-zibin/course/blob/5550c38e18f62f71c6cc4c3ba43674d3f99614d5/games/declarative/four_seasons_commons.json

### Clue Jr. v2, Texas 42 v9, and Game of the Amazons v2

- Export [Clue Jr. v1][clue-jr-v1-notebook] as `ui.js` and `piece_types.json`.
  Apply [clue-jr-v1-notebook.patch](clue-jr-v1-notebook.patch) to fit names
  inside the notebook cards.
- Export the [Texas 42 v8][texas-42-v8-spacing] reducer as `ui.js`.
  Apply [texas-42-v8-spacing.patch](texas-42-v8-spacing.patch) to clear the
  hand and tile areas of scores, bids, and hints.
- Export [Game of the Amazons v1][amazons-v1-input] as `ui.js`, `strings.json`,
  and `translations.json`. Apply [amazons-v1-input.patch](amazons-v1-input.patch)
  to orient the board to the player and offer centered tap targets and legal
  drags for the selected amazon.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply each
patch with `patch -p1` in its own export directory.

[clue-jr-v1-notebook]: https://buildplay.fun/games/9e450462-0dff-4a1e-b8e2-287957c79fed/versions/1
[texas-42-v8-spacing]: https://buildplay.fun/games/7b3a7298-e909-4dde-af22-6a57551ab9b9/versions/8
[amazons-v1-input]: https://buildplay.fun/games/5251f8a9-0461-40aa-b263-f389cbd9af63/versions/1

### Game of the Amazons v3

Export [pinned v2](https://buildplay.fun/games/5251f8a9-0461-40aa-b263-f389cbd9af63/versions/2)
as `ui.js`, `presentation.json` without `ui_code`, `ui-instructions.txt`
from `game_ui_rules`, and `translations.json` without synthesized English.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[amazons-v2-turn-guide.patch](amazons-v2-turn-guide.patch) with
`patch -p1 --fuzz=0`. Regenerate the package from the
[authored reducer](../declarative/game_of_the_amazons_ui.js) with
`python3 tools/build_archived_chess_family.py game_of_the_amazons`.

The board guides selection, landing and shooting with distinct marks.
Players can change the landing before committing the turn with an arrow.
The board also shows the active color, the newly blocked square when the
preceding position is available, and the winner when a side runs out of moves.
BuildPlay uses the standard 10×10 starting arrangement and queen-line moves.
[International Computer Games Association rules](https://wiki.icga.org/index.php?title=Amazons)

### Game of the Amazons v4

Export `declarative_ui.ui_code` from
[pinned v3](https://buildplay.fun/games/5251f8a9-0461-40aa-b263-f389cbd9af63/versions/3)
as `ui.js` with a final LF and apply
[amazons-v3-piece-input.patch](amazons-v3-piece-input.patch) with
`patch -p1 --fuzz=0`. Regenerate with
`python3 tools/build_archived_chess_family.py game_of_the_amazons`.
The reducer accepts taps on either the amazon or its square, and board markers
have no piece actions so landing and arrow taps reach their square targets.

### Turkish Draughts v2

Export [pinned v1][turkish-draughts-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `rules.txt`, `ui_instructions.txt`,
and `translations.json` without synthesized English. Take `unit_tests.json`
from the [v1 source package][turkish-draughts-v1-source]. Write sorted two-space
UTF-8 JSON and end each file with a newline. Apply
[turkish-draughts-v1.patch](turkish-draughts-v1.patch) with `patch -p1`.
Rebuild the [authored package](../declarative/turkish_draughts.json) from its
[reducer](../declarative/turkish_draughts_ui.js) with
`python3 tools/build_archived_chess_family.py turkish_draughts`.

The two-player Dama game uses the [FMJD movement and majority-capture rules][turkish-draughts-fmjd].
Men can capture forward and sideways and keep jumping as men on the promotion
rank. Kings cannot reverse direction between jumps. BuildPlay retains its
200-turn draw limit and win by capture or blockade. The board marks legal
origins and landings, previews multi-jump routes, and reports the last move
and outcome.

[turkish-draughts-v1]: https://buildplay.fun/games/21ac5ab5-2e84-47de-b58a-22e7cd630e56/versions/1
[turkish-draughts-v1-source]: https://github.com/yoav-zibin/course/blob/86cc30d2afa1e3aa60bf0b6490d332e801d6f75e/games/declarative/turkish_draughts.json
[turkish-draughts-fmjd]: https://www.fmjd.org/downloads/td/TD_eng.pdf

### Polignac v2

Export [pinned v1][polignac-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `rules.txt` from
`game_logic_rules`, `ui_instructions.txt` from `game_ui_rules`, and
`translations.json` without synthesized English. Take `unit_tests.json`
from the [v1 source package][polignac-v1-source]. Use sorted two-space
UTF-8 JSON and one trailing newline in each file. Apply
[polignac-v1.patch](polignac-v1.patch) with `patch -p1`. Rebuild the
[authored presentation](../declarative/polignac.json) with
`python3 tools/build_archived_trick_games.py polignac`.

BuildPlay plays one eight-trick deal for four players, without trumps.
It uses [Foster’s documented ace-high ranking][polignac-foster] and the
[jack penalties documented by Ducale][polignac-ducale]. The revised table
shows the led suit, legal cards, the previous trick taker and points, and
the final result. The deal uses the platform’s seeded match RNG.

[polignac-v1]: https://buildplay.fun/games/6e5642a6-c735-43d0-8e6a-3dfcf04e42e2/versions/1
[polignac-v1-source]: https://github.com/yoav-zibin/course/blob/195b62ddbccb5ba0d5d7d1c05dfcf6d4af4fe0a0/games/declarative/polignac.json
[polignac-foster]: https://www.gutenberg.org/files/53881/53881-h/53881-h.htm
[polignac-ducale]: https://bk.jeux-ducale.fr/app/uploads/2022/06/Ducale-200-jeux-RDJ.pdf#page=34

### Craps v9, Through the Ages v2, and Quarriors! v9

- Export [Craps v8][craps-v8-instructions] as `ui.js`, `boards.json`, and
  `viewport.json`. Apply [craps-v8-instructions.patch](craps-v8-instructions.patch)
  to put the complete hint and goal on wrapped lines outside the table.
- Export the [Through the Ages v1][through-the-ages-v1-stars] reducer as
  `ui.js`. Apply [through-the-ages-v1-stars.patch](through-the-ages-v1-stars.patch)
  to show earned stars during play and include the leftover-resource bonus
  in the final score.
- Export the [Quarriors! v8][quarriors-v8-summoned-attack] rules as
  `server.js`. Apply [quarriors-v8-summoned-attack.patch](quarriors-v8-summoned-attack.patch)
  to count summoned creature dice when calculating attack strength.

Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply
each patch with `patch -p1` in its own export directory.

[craps-v8-instructions]: https://buildplay.fun/games/cb76dfc6-a1a9-4a2a-9d0c-b978d9bad2d8/versions/8
[through-the-ages-v1-stars]: https://buildplay.fun/games/8b93b110-651c-4aea-bf7d-0c69f9480ec2/versions/1
[quarriors-v8-summoned-attack]: https://buildplay.fun/games/466f4538-0022-4296-b006-b4a1002b559a/versions/8

### Tombola v2 and v3

Export [pinned v1][tombola-v1] as `ui.js`, `presentation.json` without
`ui_code`, and `translations.json` without synthesized English. Use sorted,
two-space UTF-8 JSON and one trailing newline per file. Apply
[tombola-v1.patch](tombola-v1.patch) with `patch -p1` for v2, then
[tombola-v2.patch](tombola-v2.patch) for v3. Rebuild the
[authored package](../declarative/tombola.json) with
`python3 tools/build_archived_party_games.py tombola`.

BuildPlay plays a single cinquina race for 2–10 seats, with one ticket each,
rotating draws from 1–90, automatic marks, and a shared win for tickets
completed on the same draw. [Treccani][tombola-treccani] and the
[Ritorno al Futuro Italia rules][tombola-raf] describe cinquina as a row of
five within the traditional set of prizes. The board now shows the next
drawer, latest ball, row counts and every ticket's best row. The final scene
opens a winning ticket and identifies every winner in the overview. v3
marks tickets, numbers and counters as read-only so the host offers no
selection gesture on them.

[tombola-v1]: https://buildplay.fun/games/822793d5-1d94-4721-b170-ba31da15fc00/versions/1
[tombola-treccani]: https://www.treccani.it/enciclopedia/tombola/
[tombola-raf]: https://www.ritornoalfuturo.it/tombola/condizioni-di-partecipazione/

### Orapa Mine v2

Export [pinned v1][orapa-v1] as `ui.js`, `presentation.json` without
`ui_code`, `ui_instructions.txt` from `game_ui_rules`, and
`translations.json` without synthesized English. Use sorted two-space UTF-8
JSON and one trailing newline per file. Apply
[orapa-mine-v1.patch](orapa-mine-v1.patch) with `patch -p1`.
Rebuild the [authored package](../declarative/orapa_mine.json) with
`python3 tools/build_archived_optics.py orapa_mine`.

BuildPlay uses the five-gem, two-player deduction duel with seat one opening
and seat two eligible for a final attempt to draw, as in
[Playte's English rules][orapa-playte]. It retains the existing piece colors
and a draw ends the match. The board marks valid placement anchors, preserves
wave entry labels, and lets players read saved clue results.

[orapa-v1]: https://buildplay.fun/games/1f582ac0-a6cc-4fc0-a80b-fd52fa22122e/versions/1
[orapa-playte]: https://www.playte.com/91

### Black Orchestra v2

Export [pinned v1][black-orchestra-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `ui_instructions.txt` from
`game_ui_rules`, and `translations.json` without synthesized English. Take
`unit_tests.json` from the [v1 authored package][black-orchestra-source].
Use sorted two-space UTF-8 JSON and one trailing newline in each file.
Preserve line endings within the JavaScript source strings. Apply
[black-orchestra-v1.patch](black-orchestra-v1.patch) using `patch -p1`.
The [authored package](../declarative/black_orchestra.json) embeds its English
string table as `WORDS` above the [reducer](../declarative/black_orchestra_ui.js).

BuildPlay's two- and three-seat variant uses shared health, shields, and a
progress goal. The [second-edition tabletop rulebook][black-orchestra-rules]
describes the separate board, dossier, and event-card rules. The compact table
shows the active seat, action effects, the latest action and round strike, and
the team's result. Lethal strikes stop health at zero.

[black-orchestra-v1]: https://buildplay.fun/games/0da941a6-9ffe-44e6-ab94-13a06d48dbfa/versions/1
[black-orchestra-source]: https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/black_orchestra.json
[black-orchestra-rules]: https://www.world-of-board-games.com.sg/docs/Black-Orchestra-2ed.pdf

### Go 13×13 v4

Export [pinned v3][go-13-v3] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `ui_instructions.txt` from `game_ui_rules`, `tutorial.json`
with `text` and `html`, and `translations.json` without synthesized English.
Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply
[`go-13-13-v3.patch`](go-13-13-v3.patch) with `patch -p1`. The
[authored package](../declarative/go_13.json) is generated by
`python -m game_platform.tools.build_declarative_go`.

BuildPlay uses a 13×13 board, Black first, no self-capture, positional
superko, area scoring, and 7.5 komi for White. Two passes open score review.
The board highlights legal intersections and shows the last play, capture,
pass, or scoring decision. The computer resumes play if the proposed score
marks its stones dead, so players can settle those groups on the board.
See the [British Go Association rules comparison][go-bga] and the
[positional superko definition][go-superko].

[go-13-v3]: https://buildplay.fun/games/ffa5bba8-5996-48ca-87af-27d26919ef04/versions/3
[go-bga]: https://www.britgo.org/rules/compare.html
[go-superko]: https://tromp.github.io/go/gostate.pdf#page=3

### Go 13×13 v5

Export the [pinned v4][go-13-v4] reducer as `ui.js` and apply
[go-13-13-v4.patch](go-13-13-v4.patch) with `patch -p1`. The legal
intersection targets handle taps directly, including taps on stones in
score review. Board artwork stays read-only.

[go-13-v4]: https://buildplay.fun/games/ffa5bba8-5996-48ca-87af-27d26919ef04/versions/4

### Agram v2

Export [pinned v1][agram-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `ui_instructions.txt` from
`game_ui_rules`, and `translations.json` without synthesized English.
Take `unit_tests.json` from the [v1 source package][agram-original].
Use sorted two-space UTF-8 JSON and a single trailing newline per file.
Apply [agram-v1.patch](agram-v1.patch) with `patch -p1`. Rebuild the
[authored package](../declarative/agram.json) presentation with
`python3 tools/build_archived_trick_games.py agram`.

The two players use the 35-card Niger deck and the sixth trick decides the
match. BuildPlay uses a single deal with seat one leading. The shuffle uses
the platform's seeded match RNG. The compact table shows the led suit,
legal cards, and the previous trick winner without a running score.

[agram-v1]: https://buildplay.fun/games/64d0ebb3-cd88-44cc-a6f0-eec2274b8fbe/versions/1
[agram-original]: https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/agram.json

### Cheat (BS) v2

Export [pinned v1][cheat-bs-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `ui_instructions.txt`, and
`translations.json` without synthesized English. Take `unit_tests.json`
from the [v1 source package][cheat-bs-original]. Use sorted two-space UTF-8
JSON and a single trailing newline per file. Apply
[cheat-bs-v1.patch](cheat-bs-v1.patch) with `patch -p1`. Rebuild the
[authored package](../declarative/cheat_bs.json) presentation with
`python3 tools/build_archived_bluff.py cheat_bs`.

The game uses the ascending claim sequence from [Bicycle][cheat-bs-bicycle]
and [Pagat][cheat-bs-pagat]. BuildPlay opens with seat one, supports three
to six players, and gives opponents one clockwise response each until a
challenge or all pass. The move cap uses the fewest cards remaining.
The table distinguishes the active claim from the last challenge and tracks
selected cards across pages. An unchallenged final claim stays in the pile.

[cheat-bs-v1]: https://buildplay.fun/games/50aafe00-b37a-4788-81f0-ee8a9552ce3f/versions/1
[cheat-bs-original]: https://github.com/yoav-zibin/course/blob/0c338e7ed0dd80a0de9f1717e11ce80b43794dea/games/declarative/cheat_bs.json
[cheat-bs-bicycle]: https://bicyclecards.com/how-to-play/i-doubt-it
[cheat-bs-pagat]: https://www.pagat.com/beating/cheat.html

### Hanamikoji (Duel) v2

Export [pinned v1][hanamikoji-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `translations.json` without the
synthesized English entry, `rules.txt`, and `ui_instructions.txt`. Use sorted
two-space UTF-8 JSON with final newlines and a single final newline per
source or text file. Apply [hanamikoji-v1.patch](hanamikoji-v1.patch) with
`patch -p1`. Rebuild the [authored presentation](../declarative/hanamikoji.json)
from its [reducer](../declarative/hanamikoji_ui.js) with
`python3 tools/build_archived_tactical_cards.py hanamikoji`.

BuildPlay uses seat one to open and a five-round cap. The four actions,
alternating round starters, persistent favor markers, and priority for 11
charm points follow [EmperorS4's rules][hanamikoji-rules]. The table shows
scores by seat, favor ownership by marker, each Competition pair, and the
final gift counts including Secret cards. The computer balances its offer
using public gift counts and its own cards. The rules credit Kota Nakayama.

[hanamikoji-v1]: https://buildplay.fun/games/a79e990f-68a5-4074-a310-acf449b43418/versions/1
[hanamikoji-rules]: https://en.emperors4.com/game/hanamikoji

### Circe chess v2

Export [pinned v1](https://buildplay.fun/games/4335291b-65c9-4624-a0e0-8e2fe4b5f87f/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `rules.txt` from
`game_logic_rules`. Take `unit_tests.json` from the original authored package.
Use LF endings, sorted two-space UTF-8 JSON, and a final newline. Apply
[circe-chess-v1.patch](circe-chess-v1.patch) with `patch -p1`. Rebuild the
[authored package](../declarative/circe_chess.json) from the checked-in
JavaScript with `python3 tools/build_archived_chess_family.py circe_chess`.

BuildPlay uses orthodox Circe rebirth with kings excluded, and retains its
automatic 160-half-move draw cap. A reborn rook can castle with an unmoved
king. Repetition counts positions across rebirths and distinguishes only
legal en passant captures. The board highlights legal moves, check, and
rebirth and shows the reason the game ended. [WFCC Circe definition](https://www.wfcc.ch/wp-content/uploads/Agenda-Batumi-WCCC-2023.pdf#page=34)
· [Fairy Chess Classification](https://juliasfairies.com/fairy-terms/fairy-classification-project/fairy-classification-text-layout/)

### Seirawan chess v2

Export [pinned v1][seirawan-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `rules.txt`, `ui_instructions.txt`,
and `translations.json` without English. Take `unit_tests.json` from the
[original authored package][seirawan-original]. Write sorted two-space UTF-8
JSON and end each file with a newline. Apply
[seirawan-chess-v1.patch](seirawan-chess-v1.patch) with `patch -p1`. Rebuild the
[authored package](../declarative/seirawan_chess.json) from the
[reducer](../declarative/seirawan_chess_ui.js) with
`python3 tools/build_archived_chess_family.py seirawan_chess`.

The board marks legal moves, reserve choices, check, and the last move.
Players can promote to a Hawk or Elephant, and a reserve placement requires
an independently legal move. Repetition accounts for available reserve moves
and legal en passant captures. BuildPlay retains ordinary castling without
reserve placement and its 70-half-move draw limit.

[seirawan-v1]: https://buildplay.fun/games/774b3d6d-f1cc-4192-86d9-0a41be80cf7e/versions/1
[seirawan-original]: https://github.com/yoav-zibin/course/blob/108b126/games/declarative/seirawan_chess.json

### Machi Koro v11

Export [pinned v10][machi-koro-v10-market] as `ui.js`, `strings.json`, and
`translations.json`. Use final newlines and sorted two-space UTF-8 JSON.
Apply [machi-koro-v10-market.patch](machi-koro-v10-market.patch) with
`patch -p1`. The market names the selected city and places its ownership count
in a separate badge on each card.

[machi-koro-v10-market]: https://buildplay.fun/games/6c4e11ef-4ada-4fd4-b611-41b4441b6242/versions/10

### High Society v3

Export `declarative_ui.ui_code` from the [pinned v2 package][high-society-v2]
as `ui.js` with a trailing newline and apply
[high-society-v2.patch](high-society-v2.patch) with `patch -p1`.
Rebuild the [authored package](../declarative/high_society.json) with
`python3 tools/build_archived_auction_games.py high_society`.

The lot and money card artwork is passive. Legal money-card selections
and discards use the board's existing targets.

[high-society-v2]: https://buildplay.fun/games/dc9bf377-acd6-4328-9c99-45b43452fb97/versions/2

### High Society v2

Export [pinned v1][high-society-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, and `translations.json` without
synthesized English. Take `unit_tests.json` from the
[original authored package][high-society-original]. Use sorted two-space
UTF-8 JSON with final newlines and apply
[high-society-v1.patch](high-society-v1.patch) with `patch -p1`.
Rebuild the [v2 authored package](https://github.com/yoav-zibin/course/blob/0fd4d6f6357dc2c3448d4a5be8f964c4676ce0aa/games/declarative/high_society.json) with
`python3 tools/build_archived_auction_games.py high_society`.

BuildPlay follows the 16-card Osprey game for three to five players,
including the fourth green card ending, reverse auctions for disgrace,
and the poorest-player elimination. Seat one opens and a result with no
eligible winner is a draw. The table shows face-up money and won cards,
bid selection, the latest auction action, and each player's final status,
cash and eligibility. [Osprey Games rulebook][high-society-rules]

[high-society-v1]: https://buildplay.fun/games/dc9bf377-acd6-4328-9c99-45b43452fb97/versions/1
[high-society-original]: https://github.com/yoav-zibin/course/blob/108b126a6898c77bb24a18f3b9dd452eb641cc0d/games/declarative/high_society.json
[high-society-rules]: https://board-game-rules.com/wp-content/uploads/2025/01/high-society_Official-Rules.pdf

### Imhotep v2

Export [pinned v1][imhotep-v1] as `ui.js`, `presentation.json` without
`ui_code`, `ui_instructions.txt` from `game_ui_rules`, and `translations.json`
without synthesized English. Use sorted two-space UTF-8 JSON and final
newlines. Apply [imhotep-v1.patch](imhotep-v1.patch) with `patch -p1` to
reproduce the changed fields in the [authored package](../declarative/imhotep.json).

BuildPlay uses a six-round worker-placement variant for two to four players.
The [KOSMOS rulebook][imhotep-rules] describes the separate ship-and-site game.
The board keeps all actions and player resources visible, marks legal moves
and blocked spaces, and shows the last action and final score breakdown.

[imhotep-v1]: https://buildplay.fun/games/fb4cef89-6e99-4217-ab01-75e4c04eebbc/versions/1
[imhotep-rules]: https://www.yucata.de/Games/Imhotep/images/rules/rules1.pdf

### Guts v3

Export the reducer from [pinned v2][guts-v2] as `ui.js` with a final newline.
Apply [guts-v2.patch](guts-v2.patch) with `patch -p1`. Cards are passive so
keyboard and touch controls offer only Stay and Fold.

[guts-v2]: https://buildplay.fun/games/4cef2a08-10b2-49d2-aa05-9805382e5aa9/versions/2

### Guts v2

Export [pinned v1][guts-v1] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `ui_instructions.txt`, and `translations.json` without
English. Use `unit_tests.json` from the [original authored package][guts-original].
Write sorted two-space UTF-8 JSON and end each file with a newline. Apply
[guts-v1.patch](guts-v1.patch) with `patch -p1`. Rebuild the presentation in
the [authored package](../declarative/guts.json) with
`python3 tools/build_archived_card_tables.py guts`.

BuildPlay deals three cards to each of three to six players for a single deal.
Players decide in seat order and choices stay private until the last decision.
Flushes beat straights, a ranking variation documented by [Pagat][guts-rules].
The table confirms the viewer's own choice, marks the active seat and reveals
the hands that enter a contested showdown. It distinguishes a lone player
staying, a showdown win, a tie for best hand and an all-fold draw.

[guts-v1]: https://buildplay.fun/games/4cef2a08-10b2-49d2-aa05-9805382e5aa9/versions/1
[guts-original]: https://github.com/yoav-zibin/course/blob/108b126/games/declarative/guts.json
[guts-rules]: https://www.pagat.com/poker/variants/guts.html#three

### Speed v3

Export [pinned v2][speed-v2] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `rules.txt`, `ui_instructions.txt`, `tutorial.json` with
`html` and `text`, and `translations.json` without English. Take
`unit_tests.json` from the [original authored package][speed-original].
Write sorted two-space UTF-8 JSON with final newlines. Apply
[speed-v2.patch](speed-v2.patch) with `patch -p1`. Rebuild the
[authored package](../declarative/speed.json) from the
[reducer](../declarative/speed_ui.js) with
`python3 tools/build_archived_fast_cards.py speed`.

The [Ducale rules][speed-ducale] and [Pagat][speed-pagat] describe rank
adjacency, five-card hands, face-down reserves and replenishing a blocked
center. BuildPlay uses turns with up to three cards, automated draws and
a 120-action limit. The table shows legal cards and piles, turn progress,
passes and refreshes, and results. Exhausted side reserves are replenished
by shuffling the buried center cards together while keeping both tops.

[speed-v2]: https://buildplay.fun/games/2dae9817-7736-4184-b68a-831b98cae188/versions/2
[speed-original]: https://github.com/yoav-zibin/course/blob/b89cac92e15b4064a7363457fda3ca4afa565c6f/games/declarative/speed.json
[speed-ducale]: https://bk.jeux-ducale.fr/app/uploads/2022/06/cartes-a-jouer-Ducale-regle-jeu-speed-1-1.pdf
[speed-pagat]: https://www.pagat.com/patience/spit.html#speed

### Phutball v2

Export [pinned v1][phutball-v1] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `ui_instructions.txt`, and `translations.json` without
English. Write sorted two-space UTF-8 JSON and end each file with a newline.
Apply [phutball-v1.patch](phutball-v1.patch) with `patch -p1`. Rebuild the
[authored package](../declarative/phutball.json) with
`python3 tools/build_phutball.py`.

The 19×15 pitch uses shared men and chained jumps. BuildPlay ends the match
after one goal or draws at the 400-action limit. The board shows whose turn it
is, offers kick aiming when a jump is legal, and shows the consequence of
ending a kick on a goal line. The computer takes a winning jump available
during a chain. [Phutball Endgames are Hard][phutball-endgames] ·
[Phutball Draws][phutball-draws]

[phutball-v1]: https://buildplay.fun/games/d46dc80f-cb6a-4026-8d44-779eb6de5e87/versions/1
[phutball-endgames]: https://library.slmath.org/books/Book42/files/dephut.pdf
[phutball-draws]: https://www.math.ucla.edu/~sucharit/phutball.pdf

### Rook v3

Export `ui.js` from [pinned v2][rook-v2] with one trailing newline and
apply [rook-v2.patch](rook-v2.patch) with `patch -p1`. Bids, trump choices
and legal hand cards carry their own tap actions. Decorative pieces have
no actions, so they cannot intercept pointer input.

[rook-v2]: https://buildplay.fun/games/bd32b8ff-0a2e-4c3c-92c1-0f8f86f7a438/versions/2

### Rook v2

Export [pinned v1][rook-v1] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `rules.txt`, `ui_instructions.txt`, and
`translations.json` without English. Take `unit_tests.json` from the
[original package][rook-original]. Write sorted two-space UTF-8 JSON and
end each file with a newline. Apply [rook-v1.patch](rook-v1.patch) with
`patch -p1`. Rebuild the [authored package](../declarative/rook.json) from
the [reducer](../declarative/rook_ui.js) with
`python3 tools/build_archived_trick_games.py rook`.

The [Hasbro rules][rook-rules] describe four-player Classic Rook with
opposite-seat partnerships, a 41-card deck, 70-point opening bids, a
five-card nest and a 300-point target. BuildPlay uses standard suit
symbols, requires the dealer to bid after three opening passes, and caps
the match at 30 deals. The table explains each phase, highlights legal
cards, groups partners and their scores, and reports completed tricks
and contracts. The score schema permits up to 465 points after an
above-target tie leads to a further deal.

[rook-v1]: https://buildplay.fun/games/bd32b8ff-0a2e-4c3c-92c1-0f8f86f7a438/versions/1
[rook-original]: https://github.com/yoav-zibin/course/blob/b3264d42ce161f6b1b8b8f8953744723b970bbdd/games/declarative/rook.json
[rook-rules]: https://www.hasbro.com/common/documents/dad2886e1c4311ddbd0b0800200c9a66/6CD81F5B5056900B10F3889FF6C3D912.pdf

### Tabula v2

Export [pinned v1][tabula-v1] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `rules.txt`, `ui_instructions.txt`, and `translations.json`
without English. Use `unit_tests.json` from the original authored package.
Write sorted two-space UTF-8 JSON and end each file with a newline. Apply
[tabula-v1.patch](tabula-v1.patch) with `patch -p1`. Rebuild the
[authored package](../declarative/tabula.json) from the
[reducer](../declarative/tabula_ui.js) with
`python3 tools/build_archived_race_games.py tabula`.

BuildPlay uses pre-set fifteen-checker armies that race in opposite
directions. Each die is spent once, captured checkers re-enter first,
oversize bear-offs must use the farthest occupied point, and 360 actions
end in a draw. [Masters Traditional Games][tabula-masters] and
[Locus Ludi][tabula-locus] document reconstructions of the Roman game.
The board wraps the track over four rows for wider touch targets, identifies
legal steps and the active player, and reports the previous step, capture
or pass and the final result.

[tabula-v1]: https://buildplay.fun/games/5acddbf1-02ea-45c0-98c2-988cd6fecbd6/versions/1
[tabula-masters]: https://www.mastersofgames.com/rules/tabula-rules.htm
[tabula-locus]: https://locusludi.ch/wp-content/uploads/2020/05/Zenos-Tavli_ENG.pdf

### Quantum Tic-Tac-Toe v3

Export [pinned v2][quantum-v2] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `translations.json` without the
synthesized English locale, and `ui_instructions.txt`. Export `unit_tests.json`
from the stored v2 authoring package. Use sorted two-space UTF-8 JSON,
normalize line endings to LF, and end each file with a newline.
Apply [quantum_tic_tac_toe-v2.patch](quantum_tic_tac_toe-v2.patch) with `patch -p1`.

BuildPlay uses Goff's 3×3 board, numbered pairs and opponent-chosen collapse.
The opponent chooses which square holds the last mark and then plays their
own pair if the game continues. When both players make lines, the lower
highest move number wins. BuildPlay draws when fewer than two squares remain
open without a line. The board shows which squares can be played, retains
the numbers on solid marks, and highlights the latest action and the
winning line. Final moves report the winner or draw to the Portal.
[Goff's rules][quantum-rules] · [Original paper][quantum-paper]

[quantum-v2]: https://buildplay.fun/games/191562e2-f341-41c3-804e-5e2aa4ba7f88/versions/2
[quantum-rules]: https://www.cel.edu/Quantum/Tic-Tac-Toe/
[quantum-paper]: https://doi.org/10.1119/1.2213635

### Grid Chess v3

Export `ui.js`, `ui_instructions.txt`, and `translations.json` from
[pinned v2][grid-chess-v2]. Omit the synthesized English translation.
Use sorted two-space UTF-8 JSON and a final newline in each export.
Apply [grid_chess-v2.patch](grid_chess-v2.patch) with `patch -p1`.
The board offers destination outlines only for the selected piece.
Select a marked piece first, then tap a destination or drag the piece there.

[grid-chess-v2]: https://buildplay.fun/games/0e248039-4399-491f-b7c4-450082724950/versions/2

### Grid Chess v2

Export the [pinned v1 game][grid-chess-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `translations.json` without the
synthesized English locale, `rules.txt`, and `ui_instructions.txt`. Copy
`unit_tests.json` from the [original authored package][grid-chess-original].
Use sorted two-space UTF-8 JSON and a final newline in each export. Apply
[grid_chess-v1.patch](grid_chess-v1.patch) with `patch -p1`. The
[maintained package](../declarative/grid_chess.json) embeds the
[Grid Chess reducer](../declarative/grid_chess_ui.js) after its English strings.

[Stead’s original rules][grid-chess-rules] require both moves and attacks
to cross a boundary between 2×2 blocks. The repair applies that rule to
check, king safety, and castling and prohibits capturing a royal king.
BuildPlay keeps castling, en passant subject to the grid, and its 300
half-move draw. The board shows the blocks, available moves, active color,
last move, check, and the reason the match ended.

[grid-chess-v1]: https://buildplay.fun/games/0e248039-4399-491f-b7c4-450082724950/versions/1
[grid-chess-original]: https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/grid_chess.json
[grid-chess-rules]: https://mayhematics.com/v/grid.htm

### Racing Kings v2

Export the [pinned v1 game][racing-kings-v1] as `server.js`, `ui.js`,
`presentation.json` without the reducer, `translations.json` without the
synthesized English locale, `rules.txt`, and `ui_instructions.txt`. Take
`unit_tests.json` from the [v1 authored package][racing-kings-original].
Use sorted two-space UTF-8 JSON and one final newline in each export.
Apply [racing_kings-v1.patch](racing_kings-v1.patch) with `patch -p1`.
The maintained package embeds the [Racing Kings reducer](../declarative/racing_kings_ui.js)
after its English string table.

BuildPlay uses pawnless armies on opposite back ranks. White races to rank 8
and Black to rank 1, with a single Black reply to tie after a White finish.
[Lichess][racing-kings-lichess] uses a shared finish on rank 8 and forbids
either king from being put in check. The repair enforces that safety rule and
awards White the win when White finishes and Black has no reply. The board
marks the finish ranks and legal taps, shows the last move or capture, and
explains how the race ended.

[racing-kings-v1]: https://buildplay.fun/games/0ecc9d61-0df7-4092-9368-109e36752d73/versions/1
[racing-kings-original]: https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/racing_kings.json
[racing-kings-lichess]: https://lichess.org/variant/racingKings

### Codenames (Four Players) v2

Export `server.js`, `ui.js`, `rules.txt`, `ui_instructions.txt`, and
`presentation.json` from [pinned v1][codenames-four-v1]. Omit `ui_code`
from the presentation and the synthesized English entry from
`translations.json`. Export `unit_tests.json` from the original authored
package. Use sorted, two-space UTF-8 JSON and one trailing newline per file.
Apply [codenames_four_players-v1.patch](codenames_four_players-v1.patch)
with `patch -p1`. The maintained package is
[Codenames (Four Players)](../declarative/codenames_four_players.json).

BuildPlay assigns one spymaster and one operative per team. Red always
starts with nine agents against Blue's eight on a 5×5 English word grid.
The [Czech Games Edition rulebook][codenames-four-rules] describes the
first-guess requirement, one extra guess, and instant loss on the assassin.
BuildPlay uses numeric clues. The clue form now requires a number from
1 to 9 and checks overlap with unrevealed words. The board shows the active
seat and role, the guess limit, legal cards, and the latest reveal or pass.

[codenames-four-v1]: https://buildplay.fun/games/9ee0ae38-cd34-408c-973a-7981867edefb/versions/1
[codenames-four-rules]: https://cdn.meepletron.com/rulebooks/codenames/codenames-rulebook.pdf

### Shax v2

Export the [pinned v1 package][shax-v1] as `server.js`, `ui.js`,
`presentation.json` without the reducer, `translations.json` without the
synthesized English locale, and `ui_instructions.txt`. Take `unit_tests.json`
from the original authored package. Use sorted two-space UTF-8 JSON and a
trailing newline in each export. Apply [shax-v1.patch](shax-v1.patch) with
`patch -p1`. Rebuild the [authored package](../declarative/shax.json) from the
[reducer](../declarative/shax_ui.js) with
`python3 tools/build_archived_morris_games.py shax`.

The board centers each legal tap area, distinguishes the seats by symbol and
color, and names the active player, phase, last action and result. The rules
view records the latest placement, slide or removal for replay. BuildPlay
uses twelve stones per player, deferred opening removals, adjacent-only
slides, no capture on a freeing slide, and a win at two opposing stones.
It also draws at 400 actions or when there is no freeing slide.
[Davies's field account][shax-davies] and [Marin's 1931 rules][shax-marin]
document the opening and how to free a blocked player.

[shax-v1]: https://buildplay.fun/games/2f234960-ec14-48e3-9f97-6e166ef279fc/versions/1
[shax-davies]: https://mogadishuimages.wordpress.com/wp-content/uploads/2016/05/an-introduction-to-shax-a-somali-game2.pdf#page=3
[shax-marin]: https://ludii.games/data.php?gameId=671

### Duell v3

Export the reducer from [pinned v2][duell-v2] as `ui.js` and apply
[duell-v2.patch](duell-v2.patch) with `patch -p1`. The board's visible
dice and previews explicitly declare that they are artwork, so they do
not intercept the origin, landing, or bend targets beneath them.

[duell-v2]: https://buildplay.fun/games/fcc286f2-55a0-411f-86bc-91f4363673a3/versions/2

### Duell v2

Export [pinned v1][duell-v1] as `server.js`, `ui.js`, `presentation.json`,
`translations.json` and `ui_instructions.txt`. Exclude the reducer from
the presentation and the synthesized English locale from the translations.
Copy `unit_tests.json` from the [original authored package][duell-original].
Use sorted two-space UTF-8 JSON and a final newline in each file. Apply
[duell-v1.patch](duell-v1.patch) with `patch -p1`. The maintained
[package](../declarative/duell.json) regenerates its board from
[the reducer](../declarative/duell_ui.js) with
`python3 tools/build_archived_positions.py duell`.

The [Parker rulebook][duell-rules] and [David Parlett's account of
Conquest][duell-parlett] describe the exact roll distance, single optional
right-angle turn, and immediate wins by key capture or reaching the opposing
key space. BuildPlay uses nine files and eight ranks, South first, a loss
when blocked, and a 300-move draw limit. The board now previews the resulting
face for each route, shows the last roll and explains the finish. The computer
checks landing occupancy before treating the far key square as a threat.

[duell-v1]: https://buildplay.fun/games/fcc286f2-55a0-411f-86bc-91f4363673a3/versions/1
[duell-original]: https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/duell.json
[duell-rules]: https://www.spiele4us.de/wp-content/uploads/2022/10/duell-von-parker-1975-gebraucht-g003201720.pdf#page=2
[duell-parlett]: https://www.parlettgames.uk/gamester/conquest.html

### Y v2

Export [pinned v1][y-v1] as `server.js`, `ui.js`, `presentation.json`,
`translations.json` and `ui_instructions.txt`. Exclude the reducer from
`presentation.json` and the synthesized English locale from
`translations.json`. Copy `unit_tests.json` from the
[original authored package][y-original]. Use sorted two-space UTF-8 JSON
and a final newline in each file. Apply [y-v1.patch](y-v1.patch) with
`patch -p1`. Rebuild the [maintained package](../declarative/y.json) with
`python3 tools/build_archived_stone_games.py y`.

BuildPlay uses the six-cell-side regular triangle with fixed colors.
Gold moves first. A connected group wins when it touches all three sides,
and each corner counts for two sides. The board shows the three edges,
legal placements, the latest placement, and the winning group. The
[Kadon edition][y-rules] describes the objective and the optional pie
rule. [Sangwin's rules][y-triangular] show the regular triangular board.

### Y v3

Export `declarative_ui.ui_code` from [pinned v2][y-v2] as `ui.js` and
apply [y-v2.patch](y-v2.patch) with `patch -p1`. The hosted browser
audit on v2 found that tapping the board saved no placements on desktop
or phone. The game now declares the board artwork passive so the
hexagonal targets receive placement taps.

[y-v2]: https://buildplay.fun/games/0654cacd-1e4e-43ad-93a0-e94ee5d26248/versions/2
[y-v1]: https://buildplay.fun/games/0654cacd-1e4e-43ad-93a0-e94ee5d26248/versions/1
[y-original]: https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/y.json
[y-rules]: https://www.gamepuzzles.com/gameofy.htm
[y-triangular]: https://webhomes.maths.ed.ac.uk/~csangwin/hex/HexCrossBoard.pdf#page=3

### Incan Gold v2

Export [pinned v1](https://buildplay.fun/games/5177643d-116d-44a2-bca7-bf8cdf88d994/versions/1)
as `server.js`, `ui.js`, `ui_instructions.txt`, `presentation.json`,
`translations.json`, and `unit_tests.json`. Use the approved examples and
schemas from the authored package. Exclude `ui_code` from the presentation
and the synthesized English entry from the translations. Use sorted,
two-space UTF-8 JSON and one trailing newline per file. Apply
[incan-gold-v1.patch](incan-gold-v1.patch) with `patch -p1`. The maintained
package is [Incan Gold](../declarative/incan_gold.json).

BuildPlay's 2–4 player version uses three expeditions, sequential choices,
three hazard types, and shared wins for tied scores. The rules now retain
the cause and cost of a bust and clear forfeited loot at the final result.
The compact board shows the current explorer, both legal choices, revealed
hazards, and banked and at-risk treasure. The
[Gryphon rulebook](https://themindcafe.sg/wp-content/uploads/2018/02/Incan-Gold.pdf)
describes the shared treasure-splitting and repeated-hazard mechanics.

### Cabo v2

Export the rules and reducer from [pinned v1][cabo-v1] as `server.js`
and `ui.js`. Save the rest of the presentation and the seven authored
translations as `presentation.json` and `translations.json`. Use the
[original approved examples and schemas][cabo-original] for
`unit_tests.json`. Format JSON with sorted keys, two-space indentation,
UTF-8 text and one final newline. Apply [cabo-v1.patch](cabo-v1.patch)
with `patch -p1`. The maintained source is [cabo.json](../declarative/cabo.json).

The compact table shows the active player, legal piles and cards, and the
latest public action. A discard stays public while it is being taken. The
King decision highlights the inspected cards only for the player using the
power. Round review shows the revealed cards, hand totals, points and the
reason the round ended.

BuildPlay uses a two-player, five-round Cambio variant with a standard
52-card deck, known matching-card swaps, a King inspection power and a
10-point failed-call penalty. [Pagat's descriptions of folk Cabo and
Cambio][cabo-pagat] and [Bézier Games' second-edition rules][cabo-bezier]
document the related variants.

[cabo-v1]: https://buildplay.fun/games/3e418837-8a99-4cf3-a127-24c1c9ac53ad/versions/1
[cabo-original]: https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/cabo.json
[cabo-pagat]: https://www.pagat.com/draw/golf.html#power
[cabo-bezier]: https://www.board-game-rules.com/wp-content/uploads/2025/01/cabo_Official-Rules.pdf#page=1

### Old Maid (Blind Draw) v2

Export [pinned v1](https://buildplay.fun/games/29e386f9-7abe-46a7-a2c4-6ddeaf0a4110/versions/1)
as `server.js`, `ui.js`, `presentation.json`, `ui_instructions.txt` and
`translations.json`. Exclude `ui_code` from the presentation and the synthesized
English entry from the translations. Sort the JSON keys and use two-space
indentation and one trailing newline per file. Apply
[old-maid-blind-draw-v1.patch](old-maid-blind-draw-v1.patch) with `patch -p1`.
The maintained package is [Old Maid (Blind Draw)](../declarative/old_maid_blind_draw.json).

The two-player 49-card version now settles a round when the opening pairs leave
only the queen. The table highlights available draws, reports the last draw,
and shows the winner and the queen after a normal finish.
[Bicycle's rules](https://bicyclecards.com/how-to-play/old-maid/) and
[PlayMonster's rules](https://www.playmonster.com/wp-content/uploads/2018/06/OldMaid_Rules.pdf)
describe the shared blind-draw and pairing mechanics.

### Watten v2

Export [pinned v1][watten-v1] as `server.js`, `ui.js`, `presentation.json`,
`translations.json`, and `ui_instructions.txt`. The presentation excludes
`ui_code`, and the translations exclude the synthesized English entry.
Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply
[watten-v1.patch](watten-v1.patch) with `patch -p1`. The maintained source is
[watten.json](../declarative/watten.json).

The table identifies whose turn it is, the declaration choices, legal cards,
the stake and the hand result. The completed trick survives the redeal so
the cards that decided the hand remain visible. BuildPlay follows
two-player Bavarian Watten to 11 points, with three permanent Kritische,
first-trick calling, and alternating raises limited to the bettor’s own turn.
[Pagat’s two-player rules][watten-pagat] and [trumpfstich’s Bavarian rules][watten-trumpfstich]
describe these conventions and related local variations.

### Watten v3

Apply [watten-v2.patch](watten-v2.patch) to the v2 reducer, presentation,
and translations using the same export format. Shorter prompts, seat names,
and card labels fit the compact board.

[watten-v1]: https://buildplay.fun/games/125a8e58-97de-4520-a942-ed6b34f991d8/versions/1
[watten-pagat]: https://www.pagat.com/trumps/watten.html#two-three
[watten-trumpfstich]: https://www.trumpfstich.de/rules.html

### Sprouts v2

Export the [pinned v1 game][sprouts-v1] rules and reducer to `server.js` and
`ui.js` with their original line endings. Save the remaining presentation
with sorted top-level keys as `presentation.json`, the seven authored
locales as `translations.json`, and the original approved examples and
schemas from the authored package as `unit_tests.json`. Use two-space
UTF-8 JSON and a final newline for these files and for
`ui_instructions.txt`. Apply [sprouts-v1.patch](sprouts-v1.patch) with
`patch -p1`. The maintained source is [the game package](../declarative/sprouts.json).

The board shows legal starts and destinations, the server's loop preview,
the last curve and its author, and the winner when no moves remain.
North decreases the screen's vertical coordinate, so loop fallback follows
the documented compass order. BuildPlay uses normal play with four shared
spots on a 49-point lattice, fixed-length joins, and automatic loop placement.
The [original rules][sprouts-conway] and [Cambridge's NRICH guide][sprouts-nrich]
describe the freehand game that this lattice variant adapts.

[sprouts-v1]: https://buildplay.fun/games/5898ea2f-8b75-418e-8339-970ee603374d/versions/1
[sprouts-conway]: https://www.quantamagazine.org/john-conways-life-in-games-20150828/
[sprouts-nrich]: https://nrich.maths.org/games/sprouts

### Cheat (Duel) v2

Export the rules engine and reducer from the [pinned v1 game][cheat-duel-v1]
as `server.js` and `ui.js`. Use `ui_instructions.txt` for the original
English interface instructions. Save the rest of the declarative UI and the
seven authored translations and approved examples as `presentation.json`,
`translations.json`, and `unit_tests.json`, using sorted two-space UTF-8
JSON. End each file with one newline and apply
[cheat-duel-v1.patch](cheat-duel-v1.patch) with `patch -p1`. The maintained
package is [cheat_duel.json](../declarative/cheat_duel.json).

The challenger can explicitly accept a final claim. The table shows the
active player, legal plays, selections across hand pages, revealed cards and
who picks up the pile. BuildPlay follows the familiar Ace-to-King cycle with
two 26-card hands, one to four cards per claim, the challenge winner playing
next, and a 150-move backstop.
[Pagat rules][cheat-duel-pagat] · [Bicycle rules][cheat-duel-bicycle]

[cheat-duel-v1]: https://buildplay.fun/games/c91d806b-d261-4fa5-9eda-400ff6b20089/versions/1
[cheat-duel-pagat]: https://www.pagat.com/beating/cheat.html
[cheat-duel-bicycle]: https://bicyclecards.com/how-to-play/i-doubt-it

### Junction Words v2

Export [pinned v1][junction-words-v1]. Write the server code and reducer to
`server.js` and `ui.js`, the English rules and interface instructions to
`rules.txt` and `ui_instructions.txt`, and the remaining presentation and
seven authored translations to `presentation.json` and `translations.json`.
Use the original [Junction Words package][junction-words-package] for
`tutorial.json`, `images.json`, and `unit_tests.json`. Use sorted two-space
UTF-8 JSON and one trailing newline in every file. Apply
[junction-words-v1.patch](junction-words-v1.patch) with `patch -p1`.

The board identifies playable lanes and words, previews points, and keeps the
last placement or refresh visible through the turn change. The result names
the winner or draw and explains how play ended. The two- and three-player
BuildPlay rules use a shared English word market, seven five-letter lanes,
crossing bonuses and an optional refresh when blocked. The
[Hasbro Scrabble rules][junction-words-hasbro] document the related convention
that new words must agree with letters already on the board.

### Junction Words v3

Apply [junction-words-v2.patch](junction-words-v2.patch) to the v2 reducer.
The letter cells are passive, and the selected lane reports its selection
to the host. The board and scoring rules carry over from v2.

[junction-words-v1]: https://buildplay.fun/games/5fb5db54-129f-4020-963c-4340e5138a7e/versions/1
[junction-words-package]: https://github.com/yoav-zibin/course/blob/592d3367bb7ea457fc1a79d6193687a6e6fb730b/games/declarative/junction_words.json
[junction-words-hasbro]: https://www.hasbro.com/common/documents/dad2884b1c4311ddbd0b0800200c9a66/1A93F5AE19B9F369102938CC2275C388.pdf

### Scrabble v2

Export [pinned v1](https://buildplay.fun/games/866f8f6a-c036-43aa-9d81-27023fd7e056/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`ui_instructions.txt` from `game_ui_rules`. Export `translations.json` without
synthesized English and take `unit_tests.json` from the retained v1 authoring
contract. Use sorted two-space UTF-8 JSON and one final LF in every file.
Apply [scrabble-v1.patch](scrabble-v1.patch) with `patch -p1 --fuzz=0` and
restore the reducer to `declarative_ui.ui_code`.

The board guides placement from the center star or an existing word.
It displays draft scores, the last play, rack counts and final results.
The rules reject gaps on the opening play and count legal zero-point plays
toward the six-scoreless-turn ending. BuildPlay retains two to four
players, automatic TWL06 checking for words up to eight letters, and ties
at the highest adjusted score.
[Hasbro Scrabble rules](https://www.hasbro.com/common/instruct/Scrabble%2CStandard.PDF) ·
[NASPA tournament rules](https://www.scrabbleplayers.org/rules/rules-20161201.pdf).

### Cootie v2

Export the [pinned v1 game][cootie-v1]. Write its rules engine, presentation
reducer, rules and interface instructions to `server.js`, `ui.js`,
`rules.txt` and `ui_instructions.txt`. Save the rest of the declarative UI,
the seven authored translations, and the approved examples from the original
`games/declarative/cootie.json` as `presentation.json`, `translations.json`
and `unit_tests.json`. Use sorted two-space UTF-8 JSON and one trailing newline
per file. Apply `cootie-v1.patch` with `patch -p1`. The updated package is
[cootie.json](../declarative/cootie.json).

The compact table names the active player, shows what each die face earns and
reports whether the latest roll added a part, needed a body or head first, or
found a complete set. The table shows each player's progress toward thirteen
parts and distinguishes a completed bug, the roll-limit draw, and a match
ended by the platform. BuildPlay keeps its 2–4 player variant with one roll
per turn, two eyes, two antennae and legs available once the body is in place.
[Hasbro's classic rules][cootie-hasbro] describe the edition that uses a bonus
roll and requires the head before adding legs.

[cootie-v1]: https://buildplay.fun/games/78548b70-be4b-4362-9e9d-4236494b9682/versions/1
[cootie-hasbro]: https://www.hasbro.com/common/documents/dad2614e1c4311ddbd0b0800200c9a66/7D4CE46E5056900B105B480077B3AAF3.pdf

### Sic Bo v2

Export [pinned v1][sic-bo-v1]. Write `declarative_ui.ui_code` to `ui.js`, the
remaining presentation to `presentation.json`, the seven authored locales to
`translations.json`, and the English interface instructions to
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and one trailing
newline per file. Apply [sic-bo-v1.patch](sic-bo-v1.patch) with `patch -p1`.
The authored package is [sic_bo.json](../declarative/sic_bo.json).

Choose a bet family, check the payout, set the stake, and confirm the roll.
The board names the player to act and records the previous wager, dice total,
and points won or lost. It shows the result at the end of round eight and
identifies platform timeouts. BuildPlay uses two players, alternating individual
rolls, virtual points, and its own paytable. [GRA-approved Marina Bay Sands
rules][sic-bo-mbs] and [Resorts World Sentosa rules][sic-bo-rws] document the
three-die wager families and triple exceptions.

[sic-bo-v1]: https://buildplay.fun/games/efd5fa65-d8b6-4bea-b650-f94788ef0498/versions/1
[sic-bo-mbs]: https://www.gra.gov.sg/docs/default-source/game-rules/mbs/dice-games/mbs-sic-bo-game-rules---ver.-6.pdf#page=3
[sic-bo-rws]: https://www.gra.gov.sg/docs/default-source/game-rules/rws/semi-automated-etg-games/rws-game-rules---sic-bo-%28open-cover%29-%28electronic-table-game%29.pdf#page=5

### Jeson Mor v2

Export [pinned v1][jeson-mor-v1] and apply [jeson-mor-v1.patch](jeson-mor-v1.patch)
with `patch -p1`. Write `declarative_ui.ui_code` to `ui.js`, the remaining
presentation to `presentation.json`, the seven authored locales to
`translations.json`, and the English UI instructions to `ui_instructions.txt`.
Use sorted two-space UTF-8 JSON and end each file with a newline. The authored
package is in [jeson_mor.json](../declarative/jeson_mor.json).

White opens at the bottom and the coordinates match the rules. Players can tap
or drag highlighted knights to legal destinations and see the active side,
captures, e5 control and the result. The BuildPlay variant uses nine knights
per side on a 9×9 board, immediate wins for leaving e5 or taking the last
opposing knight, loss with no legal move, and a draw after 400 moves without
a winner. [igGameCenter rules][jeson-mor-iggamecenter] · [Gambiter rules][jeson-mor-gambiter]

[jeson-mor-v1]: https://buildplay.fun/games/5842a776-5df9-491d-b263-0d7db10c67b9/versions/1
[jeson-mor-iggamecenter]: https://www.iggamecenter.com/en/rules/jesonmor
[jeson-mor-gambiter]: https://gambiter.com/chess/variants/Jeson_mor.html

### Lewis & Clark v2

Export [pinned v1][lewis-and-clark-v1] and write the server code, UI code,
and game rules to `server.js`, `ui.js`, and `rules.txt`. Serialize the rest
of the declarative UI and the seven authored translations in
`presentation.json` and `translations.json`. Use sorted two-space
UTF-8 JSON and one trailing newline per file. Apply
`lewis-and-clark-v1.patch` with `patch -p1`.

The board shows the numbered route, camp and scout positions, and named
cargo. Legal actions are grouped by task. The controls name characters and
village places and spell out costs and effects. At the action limit the
result shows who won without claiming they reached Fort Clatsop. The
Partisan can copy another eligible character once per activation. The rules
text identifies Joseph Gravelines as a passive character and describes the
action limit consistently.

BuildPlay adapts the original 2013 rules and downstream reset FAQ for two
expeditions. Its 640-action limit ranks camp position, then scout position.
[Publisher rulebook][lewis-and-clark-rules] · [Publisher FAQ][lewis-and-clark-faq]

[lewis-and-clark-v1]: https://buildplay.fun/games/c52bfcb9-7586-420f-b45e-bef766e1357e/versions/1
[lewis-and-clark-rules]: https://www.ludonaute.fr/en/lewis-clark-downloads/
[lewis-and-clark-faq]: https://test.ludonaute.fr/lewisclark-faq-2/

### Categories (Two-player) v2

Export the [pinned v1 game][categories-two-player-v1]. Write the reducer to
`ui.js` and serialize the rest of `declarative_ui`, the seven authored
translations, and the visibility flag as `presentation.json`,
`translations.json`, and `all_state_public.json`. Use sorted two-space UTF-8
JSON and one trailing newline per file. Apply `categories-two-player-v1.patch`
with `patch -p1`.

Players can tap any unused animal or check a typed word before playing it.
The board shows the active seat, the last answer, and the unused words.
Concession requires confirmation and explains the ending. The open position
allows direct pass-and-play turns. BuildPlay keeps two seats, the fixed list
of 17 English animal names beginning with A, and untimed elimination by
concession. [Western DuPage Special Recreation Association activity manual][categories-wdsra]
· [Southfolk’s Categories rules][categories-southfolk]

[categories-two-player-v1]: https://buildplay.fun/games/f34b666f-5f01-41d1-9b82-926280157656/versions/1
[categories-wdsra]: https://www.wdsra.com/pdfs/Pages/Games%20and%20Activities%20Manual%202017.pdf#page=168
[categories-southfolk]: https://southfolk.com.au/activity/tabletop-categories/
### Königrufen v2

Export the [pinned v1 game][koenigrufen-v1] and use the approved authoring
examples from `games/declarative/koenigrufen.json`. Write server code, UI
code, and UI instructions to `server.js`, `ui.js`, and
`ui_instructions.txt`. Serialize the rest of the declarative UI, the seven
authored translations, and the approved schemas and examples to
`presentation.json`, `translations.json`, and `unit_tests.json`. Use sorted
two-space UTF-8 JSON and one trailing newline per file. Apply
`koenigrufen-v1.patch` with `patch -p1` to reconstruct the edited fields.

The caller taps a king on the table and can see which calls mean playing solo.
The board names the active player, highlights legal cards and retains the
last completed trick with its winner and points. The final table shows the
winning side and both sides' totals. BuildPlay uses a 36-card, nine-trick
variant for four players, with self-calls allowed and any card legal when
void in the led suit. The [Piatnik rulebook][koenigrufen-piatnik] and
[Mühlviertler Tarockcup rules][koenigrufen-tarockcup] describe the Austrian
game that the BuildPlay variant adapts.

[koenigrufen-v1]: https://buildplay.fun/games/fb8da1b3-ef0e-47ab-8683-9816144b3a86/versions/1
[koenigrufen-piatnik]: https://www.piatnik.com/uploads/media/default/0001/05/041040e18620720f3a0d4b7d6a04f1709191a5d3.pdf
[koenigrufen-tarockcup]: https://www.haudum.at/userupload/editorupload/files/tarockcup/dokumente/Spielregeln_Tarockcup.pdf

For Königrufen v3, export `declarative_ui.ui_code` from the
[pinned v2 game][koenigrufen-v2] as `ui.js` and apply
`koenigrufen-v2.patch` with `patch -p1`. The card artwork and highlights
declare no actions so taps reach the king-call and legal-play targets.

[koenigrufen-v2]: https://buildplay.fun/games/fb8da1b3-ef0e-47ab-8683-9816144b3a86/versions/2

### Bura v2

Export the [pinned v1 authoring package](https://buildplay.fun/games/7af5b0e5-4ffb-4686-b73f-c3890a1568ff/versions/1).
Write its rules engine and UI reducer to `server.js` and `ui.js`. Serialize
the rest of `declarative_ui` and the seven authored translations as
`presentation.json` and `translations.json` in sorted two-space UTF-8 JSON.
End each file with one newline and apply `bura-v1.patch` with `patch -p1`.

The compact table shows the active seat, captured points, the current lead,
the previous trick winner and the last deal result. Highlights restrict lead
selections to one suit and responses to the required count. Special hands
have a single play button. Claims below 31 points require confirmation, and
the computer sheds weaker cards first when discarding cards of equal value
and trump status. BuildPlay retains two seats, open play, three-card hands,
a race to three points, two points for a false claim, and a seven-deal cap.
[Pagat’s Bura rules](https://www.pagat.com/aceten/bura.html)

For Mystery of the Abbey v2, export the [pinned v1 authoring package][abbey-v1].
Write the rules engine, board reducer and UI instructions to `server.js`, `ui.js`
and `ui_instructions.txt`. Serialize the declarative UI without `ui_code`, the
seven authored translations and the existing approved examples with their
schemas to `presentation.json`, `translations.json` and `unit_tests.json`.
Use sorted two-space UTF-8 JSON and one trailing newline per file.
Apply `mystery-of-the-abbey-v1.patch` with `patch -p1`.

The board highlights adjacent rooms and available questions, keeps all three
deduction traits visible, and confirms accusations. It distinguishes a correct
accusation, elimination and the round limit. Thin and fat now match the
authoritative traits, and computer players take a shortest route to an
unquestioned monk. BuildPlay uses six rooms, eight suspects, public evidence,
three strikes and a twenty-round move budget for two to four seats. The
[Days of Wonder rulebook][abbey-rules] documents the tabletop edition.

[abbey-v1]: https://buildplay.fun/games/669f4a79-14e8-492f-ae13-30ee4885ce53/versions/1
[abbey-rules]: https://cdn.svc.asmodee.net/production-daysofwonder/uploads/2024/07/ma_rules_en.pdf

For XCOM: The Board Game v3, export [pinned v2][xcom-v2]. Serialize
`declarative_ui` without `ui_code` to `presentation.json` using sorted
two-space UTF-8 JSON with one trailing newline. Apply
`xcom-the-board-game-v2.patch` with `patch -p1`. This removes the old
panel background, which extended beyond the compact board and overlapped it.

For XCOM: The Board Game v2, export the [pinned v1 package][xcom-v1].
Write the server and presentation code verbatim to `server.js` and `ui.js`.
Serialize the remainder of `declarative_ui`, the seven authored translations,
the original approved examples and schemas, and the visibility flag to
`presentation.json`, `translations.json`, `unit_tests.json`, and
`all_state_public.json`. Use sorted two-space UTF-8 JSON with one trailing
newline. Apply `xcom-the-board-game-v1.patch` with `patch -p1`.

The compact team board names the active player, previews action effects,
reports the last action and round-end strike, and distinguishes victory,
health depletion, and the round limit. The cooperative position is public
so pass-and-play can advance directly. Lethal strikes stop health at zero.
BuildPlay uses an untimed two- or three-seat variant with shared health,
one action per seat per round, and a goal of 10 progress within eight
rounds. The [Fantasy Flight Games rules][xcom-rules] describe the tabletop game.

[xcom-v1]: https://buildplay.fun/games/e38da431-07be-4e7a-9611-362d4df34475/versions/1
[xcom-v2]: https://buildplay.fun/games/e38da431-07be-4e7a-9611-362d4df34475/versions/2
[xcom-rules]: https://images-cdn.fantasyflightgames.com/filer_public/54/ec/54ec74ce-1584-4354-9677-7fe1b1085b08/xcom_rules_reference.pdf

For Janggi v10, export [pinned v9][janggi-v9] and write its presentation
code to `ui.js` with one trailing newline. Apply `janggi-v9.patch` with
`patch -p1`. Pass-and-play shows the active player's name and keeps the
board facing the same direction through moves and replays.

For Janggi v9, export the [pinned v8 authoring package][janggi-v8].
Write the server and UI code and the UI instructions to `server.js`, `ui.js`
and `ui_instructions.txt`. Serialize the rest of `declarative_ui`, the seven
authored translations, the approved examples and schemas, and the visibility
flag to `presentation.json`, `translations.json`, `unit_tests.json` and
`all_state_public.json`. Use sorted two-space UTF-8 JSON and end each file
with one newline. Apply `janggi-v8.patch` with `patch -p1`.

The generals start at the palace centers. Cannons cannot give diagonal check
through another cannon. The compact board draws the intersections and palace
lines, marks legal destinations and the last move, and names the reason for
each ending. BuildPlay uses a fixed inner-elephant formation, checkmate,
optional passes outside check, a bikjang draw claimed by passing, and draws
after two consecutive passes or 240 turns. See the
[Korean Janggi Association movement guide][janggi-kja] and the
[Korean Janggi Federation tournament rules][janggi-kojf].

[janggi-v8]: https://buildplay.fun/games/544109aa-ca2e-4ee3-b057-8d6165708992/versions/8
[janggi-v9]: https://buildplay.fun/games/544109aa-ca2e-4ee3-b057-8d6165708992/versions/9
[janggi-kja]: https://koreajanggi.cafe24.com/business/business3.php
[janggi-kojf]: https://kojf.net/theme/sample30/html/content03.php

For Cartographers (Two-Player) v7, export the [pinned v6 authoring package][cartographers-two-player-v6].
Write the server and UI code, rules, and UI instructions to
`server.js`, `ui.js`, `rules.txt`, and `ui_instructions.txt`. Serialize the
rest of the UI package, the seven authored translations, and the approved
examples with their schemas as `presentation.json`, `translations.json`, and
`unit_tests.json`. Use sorted two-space UTF-8 JSON and end each file with a
newline. Apply `cartographers-two-player-v6.patch` with `patch -p1`.

The board shows the revealed card, legal squares, the active seat, current
scoring objectives, both totals, and the last placement or pass. Players
preview placements before confirming. Markers land on squares the shape
covers, including shapes with an empty bounding-box corner. Match views
reveal the deck through the current card. BuildPlay's two-player adaptation
uses 7×7 maps, twelve shared cards, scoring every three cards, forced
passes when no shape fits, and a draw on equal totals. The [Thunderworks
rulebook][cartographers-rulebook] describes the tabletop game.

[cartographers-two-player-v6]: https://buildplay.fun/games/75e2c2ff-7fcc-4c35-af8c-1ec92ba6c8a1/versions/6
[cartographers-rulebook]: https://cdn.shopify.com/s/files/1/0525/7753/4134/files/CART-Rulebook-Web.pdf?v=1684163799

For Take-away Nim v7, export the [pinned v6 authoring package][take-away-nim-v6].
Write the server code, UI code and UI instructions to `server.js`, `ui.js`
and `ui_instructions.txt`. Serialize the rest of `declarative_ui`, the seven
authored translations, and the existing approved examples and schemas as
`presentation.json`, `translations.json` and `unit_tests.json`. Use sorted,
two-space UTF-8 JSON with one trailing newline per file. Apply
`take-away-nim-v6.patch` with `patch -p1`.

The compact board names the active player, shows the number of stones left,
and marks the stones removed on the previous turn. Only legal take buttons
appear, and the empty pile shows who took the last stone. BuildPlay uses
15 stones and two players, who alternate taking one to three stones. Taking
the last stone wins. [University of Maryland one-pile Nim notes][one-pile-nim]
· [UCLA Math Circle take-away games][take-away-games]

[take-away-nim-v6]: https://buildplay.fun/games/ff4a4668-8ec4-4274-b2d3-508cc64b282c/versions/6
[one-pile-nim]: https://www.cs.umd.edu/~gasarch/TOPICS/nimnotes.pdf#page=1
[take-away-games]: https://circles.math.ucla.edu/circles/lib/data/Handout-1824-1659.pdf#page=1

For Seega v9, export the [pinned v8 authoring package][seega-v8].
Write the server and UI code and the UI instructions to `server.js`,
`ui.js` and `ui_instructions.txt`. Serialize the rest of `declarative_ui`
as `presentation.json`, the seven authored translations as
`translations.json`, the existing examples and schemas as
`unit_tests.json`, and the state visibility flag as
`all_state_public.json`. Use sorted, two-space UTF-8 JSON and end each
file with a newline. Apply `seega-v8.patch` with `patch -p1`.

The larger grid identifies the active side, shows the pieces still to place,
marks legal selections and destinations, and previews optional capture chains.
The last turn and the reason for the result remain visible. Both seats see the
same board, so pass-and-play can skip the handoff. The first player starts
movement by entering the protected centre, or removes one enemy piece if
unable to enter. A capture from that first move can continue with the same
piece. Elimination wins. Two consecutive passes or 120 total turns end by
piece count. [Quinta da Raza rule sheet][seega-rule-sheet] ·
[Historical account and examples][seega-history]

[seega-v8]: https://buildplay.fun/games/f6206e6c-a71b-4334-a979-6ae91a328906/versions/8
[seega-rule-sheet]: https://quintadaraza.pt/wp-content/uploads/2024/11/Instructions-Seega-Game_EN.pdf#page=4
[seega-history]: https://www.rarebooksocietyofindia.org/book_archive/196174216674_10152096483196675.pdf#page=84

For Dragonimo v2, export the [pinned v1 authoring package][dragonimo-v1].
Write its server code, UI code and UI instructions to `server.js`, `ui.js`
and `ui_instructions.txt`. Serialize the declarative UI without `ui_code`,
the seven authored translations and the approved examples with their schemas
as `presentation.json`, `translations.json` and `unit_tests.json`. Use
sorted, two-space UTF-8 JSON and one trailing newline per file. Apply
`dragonimo-v1.patch` with `patch -p1`.

The board identifies the active seat, previews the next total on each button,
highlights the latest addition and reports the actual total at the finish.
A platform ending without a board winner displays “Match ended.” The two-to-five
player race uses a shared total, adds one or two each turn and awards the win
at 10 or 11. [Cambridge NRICH][dragonimo-nrich] describes the related Race to 10.

[dragonimo-v1]: https://buildplay.fun/games/82364db2-5c74-4fb3-8297-a454fce1d74f/versions/1
[dragonimo-nrich]: https://nrich.maths.org/problems/got-it?tab=help

For Oware v6, export the [pinned v5 authoring package][oware-v5].
Write its UI code and UI instructions to `ui.js` and `ui_instructions.txt`.
Serialize the declarative UI without `ui_code` and the seven authored
translations as `presentation.json` and `translations.json` using sorted,
two-space UTF-8 JSON. End each file with a newline and apply
`oware-v5.patch` with `patch -p1`.

The board gives each row its own captured total, outlines legal pits, explains
mandatory feeding, marks the last sow and captures, and names the winner or
draw with the ending reason. BuildPlay's Abapa rules cancel a grand-slam
capture, end play at six or fewer seeds or when feeding is impossible, and
leave unsown or uncaptured seeds on the board. [World Nomad Games][oware-rules]

[oware-v5]: https://buildplay.fun/games/b48c72c8-b499-4526-b0e7-d326d76e13f2/versions/5
[oware-rules]: https://worldnomadgames.com/media/images/2018/08/30/29-oware-rules-en.pdf

For Hackenbush v6, export the [pinned v5 authoring package][hackenbush-v5].
Write the server code, UI code and UI instructions to `server.js`, `ui.js`
and `ui_instructions.txt`. Serialize the declarative UI without `ui_code`,
the seven authored translations and the existing examples with their schemas
as `presentation.json`, `translations.json` and `unit_tests.json`. Use sorted,
two-space UTF-8 JSON and one trailing newline per file. Apply
`hackenbush-v5.patch` with `patch -p1`.

The board marks legal cuts, draws Blue with single lines and Red with double
lines, and supports zoom. A cross marks the last cut and faded edges show
which other branches fell. Normal endings report a winner even in free games.
BuildPlay uses a fixed four-stalk Blue–Red board with Blue starting. Each move
cuts one edge of the player's color, all disconnected edges fall, and the
first player with no legal cut loses. [Berkeley Math Circle][hackenbush-rules]

[hackenbush-v5]: https://buildplay.fun/games/dfe9ea4a-c283-43b8-8ae7-22dbcd74d091/versions/5
[hackenbush-rules]: https://mathcircle.berkeley.edu/sites/default/files/archivedocs/2008_2009/lectures/0809lecturespdf/numbers%26games.pdf

For Gobblet v9, extract `declarative_ui.ui_code` from the [pinned v8
package][gobblet-v8] to `ui.js` with one trailing newline and apply
`gobblet-v8.patch` with `patch -p1`. Decorative piece artwork is explicitly
noninteractive so it cannot intercept taps intended for the legal targets.

[gobblet-v8]: https://buildplay.fun/games/6d9124c9-dd2e-40a0-be98-2e6b9dccdae5/versions/8

For Gobblet v8, export the [pinned v7 authoring package][gobblet-v7].
Write the server code, UI code and UI instructions to `server.js`, `ui.js`
and `ui_instructions.txt`. Serialize the declarative UI without `ui_code`,
the seven authored translations, and the existing examples with schemas
as `presentation.json`, `translations.json` and `unit_tests.json`.
Use sorted, two-space UTF-8 JSON and one trailing newline per file.
Apply `gobblet-v7.patch` with `patch -p1`.

The board outlines playable sources and destinations, shows covered
pieces below the top piece, and marks the last move and the winning line.
Terminal views no longer advertise legal moves. BuildPlay's 4×4 variant
keeps all available sizes playable from an open reserve, allows larger
pieces to cover smaller pieces of either color, and draws on the third
occurrence of the same position with the same side to move. It uses
reversible selection and public stacks. [Blue Orange rules][gobblet-rules]

[gobblet-v7]: https://buildplay.fun/games/6d9124c9-dd2e-40a0-be98-2e6b9dccdae5/versions/7
[gobblet-rules]: https://blueorangegames.eu/wp-content/uploads/2023/04/Gobblet-Rules-EN.pdf


For Morabaraba v8, export the [pinned v7 authoring package][morabaraba-v7].
Write the server code, UI code, rules and UI instructions to
`server.js`, `ui.js`, `rules.txt` and `ui_instructions.txt`. Serialize
the declarative UI without `ui_code`, the seven authored translations,
and the existing examples with their schemas as `presentation.json`,
`translations.json` and `unit_tests.json`. Use sorted, two-space UTF-8
JSON and one trailing newline per file. Apply `morabaraba-v7.patch`
with `patch -p1`.

The board shows the active side and reserves, offers legal placements
and movement directly on the board, and previews mills until the player
chooses an eligible capture. It marks the latest turn and explains the
result. Forfeits report the winner in free and staked matches. BuildPlay
uses 12 cows per side, one capture per turn, flying with exactly three
cows, and draws on a full board or after 10 capture-free turns when both
sides have three cows (40 otherwise). The federation rules include a
tournament restriction on immediately moving back between two mills.
[Mind Sports South Africa][morabaraba-mssa] · [Afrilingua's rules][morabaraba-afrilingua]

[morabaraba-v7]: https://buildplay.fun/games/9161d33c-4617-4930-a5dd-f1f370b63b6a/versions/7
[morabaraba-mssa]: https://esportscommentator.blogspot.com/2015/04/generally-accepted-rules-for-game-of_4.html
[morabaraba-afrilingua]: https://afrilingua.ai/arcade/morabaraba

For Kisolo v9, export the [pinned v8 authoring package][kisolo-v8].
Write `server_code`, the UI code and the UI instructions to `server.js`,
`ui.js` and `ui_instructions.txt`. Serialize the declarative UI without
`ui_code`, the seven authored translations and the existing examples with
their schemas as `presentation.json`, `translations.json` and
`unit_tests.json`. Use sorted, two-space UTF-8 JSON and one trailing newline
per file. Apply `kisolo-v8.patch` with `patch -p1`.

The displayed rows follow the two counterclockwise circuits and keep facing
pits aligned. The board distinguishes sowing from mandatory captures, shows
front-row totals and marks the source and emptied pits from the last move.
The terminal view has no legal pits and gives the reason for a win or draw.
The BuildPlay variant uses a regular 4×7 opening with three seeds per pit,
compulsory facing captures, a relay from the next occupied pit, an occupied
previous landing pit for relay captures, a front-row win and digital draw
limits. [Townshend, pp. 45–47][kisolo-townshend] ·
[Digital Ludeme Project][kisolo-ludii]

[kisolo-v8]: https://buildplay.fun/games/d6d9c54e-1953-411c-a05b-e06f00716e19/versions/8
[kisolo-townshend]: https://urem.ulb.ac.be/IMG/pdf/1582-pdf-mancala_zaire_townshend_cedaf_1977.pdf#page=47
[kisolo-ludii]: https://ludii.games/details.php?keyword=Kisolo

For Omweso v7, export the [pinned v6 authoring package][omweso-v6].
Write the server code, UI code, description and instructions to
`server.js`, `ui.js`, `description.txt` and `ui_instructions.txt`.
Serialize the UI package without `ui_code`, the seven authored
translations and the approved examples with their schemas as
`presentation.json`, `translations.json` and `unit_tests.json`.
Use sorted, two-space UTF-8 JSON and a trailing newline in each file.
Apply `omweso-v6.patch` with `patch -p1`.

Both seats sow counterclockwise, captures take the two physically facing
pits, and captured seeds are sown starting in the pit after the capturing
lap's source. The board highlights playable pits, shows the selected seed
count before confirmation, marks the last sow and captures, and explains
the outcome. BuildPlay uses fixed inner rows of four seeds per pit, automatic
reverse capture from the player's own four leftmost columns only when the
normal first lap would miss, and a 400-turn draw limit. Tournament special
wins are omitted. [International Omweso Society][omweso-society] ·
[Uganda Ministry of Gender, Labour and Social Development][omweso-ministry]

[omweso-v6]: https://buildplay.fun/games/7c6c36dc-2083-4ed7-ae02-693cb7bfc260/versions/6
[omweso-society]: https://www.geocities.ws/omweso/BasicRules.html
[omweso-ministry]: https://mglsd.go.ug/department-of-family-and-cultural-affairs/

For Ataxx v9, extract `server_code` from the [pinned v8 package][ataxx-v8]
as `server.js` with one trailing newline. Apply `ataxx-v8.patch` with
`patch -p1`. Either player now wins when they convert the opponent's final
piece. All other endings still use the same piece-count rule.

[ataxx-v8]: https://buildplay.fun/games/0bd0b8dc-9aeb-4081-9e3c-5da7ae9554e4/versions/8

For Ataxx v8, export the authoring package pinned at [v7][ataxx-v7].
Write the server code, UI code and instructions to `server.js`, `ui.js`
and `ui_instructions.txt`. Serialize the declarative UI without `ui_code` as
`presentation.json`, the seven authored translations as `translations.json`,
and the existing approved examples and schemas as `unit_tests.json`.
Use sorted, two-space UTF-8 JSON and a trailing newline in each file.
Apply `ataxx-v7.patch` with `patch -p1`.

The compact board outlines playable pieces and distinguishes clone and jump
destinations. It shows both piece counts, the active player, the last move,
conversions, automatic passes, and the final result. BuildPlay uses the
two-player, unblocked 7×7 board with opposite-corner starts and settles by
piece count after a full board, elimination, no legal moves, or 300 moves.
[Leland owner's manual][ataxx-leland] · [Ribeiro et al.][ataxx-ribeiro]

[ataxx-v7]: https://buildplay.fun/games/0bd0b8dc-9aeb-4081-9e3c-5da7ae9554e4/versions/7
[ataxx-leland]: https://pixelsarcadegames.com/wp-content/uploads/2025/07/Ataxx_-_1990_-_Leland_Corp.pdf#page=5
[ataxx-ribeiro]: https://www3.dcc.fc.up.pt/~pribeiro/pubs/pdf/ribeiro-infedu2009.pdf#page=3

For Domineering v7, start with the [pinned v6 package][domineering-v6].
Extract `server.js`, `ui.js` and `ui_instructions.txt`. Serialize the
declarative UI without `ui_code` as `presentation.json`, the seven authored
translations as `translations.json`, and the existing approved examples and
schemas as `unit_tests.json`. Use sorted, two-space UTF-8 JSON and a trailing
newline in each file. Apply `domineering-v6.patch` with `patch -p1`.

The compact 6×6 board shows the active player's name and domino direction.
Arrows mark legal starting squares. Each placed domino spans two cells,
and a white outline marks the last placement. The outcome names the winner
and shows which side ran out of placements. Vertical still starts, and the
first side unable to place a domino loses. [UC Berkeley GamesCrafters][domineering-berkeley]
· [Cambridge University Press][domineering-cambridge]

[domineering-v6]: https://buildplay.fun/games/a5275b2a-5fab-4d10-ad98-722537e06f94/versions/6
[domineering-berkeley]: https://gamescrafters.berkeley.edu/games.php?game=domineering
[domineering-cambridge]: https://doi.org/10.1017/9781316135167.021

For Sim v8 (`079a76b2-2a42-44b5-9de6-0ccf5fc54328`), export the
authoring package pinned at v7. Write the server code, UI code, rules and UI
instructions to `server.js`, `ui.js`, `rules.txt` and `ui_instructions.txt`.
Serialize the rest of `declarative_ui` as `presentation.json` and the seven
authored translations as `translations.json`. Use sorted two-space UTF-8 JSON
and one trailing newline in each file. Apply `sim-v7.patch` with `patch -p1`
and restore the changed fields.

Choose two numbered dots to claim their line. The available second dots are
highlighted. Green lines are solid and pink lines are dashed. The result
outlines the losing triangle. The computer takes an unclaimed line that
avoids closing its own triangle whenever it has one. The two-player,
six-dot rules count triangles formed by the original dots.
[Published v7](https://buildplay.fun/games/079a76b2-2a42-44b5-9de6-0ccf5fc54328/versions/7)
· [Canadian Mathematical Society rules](https://cms.math.ca/wp-content/uploads/2026/02/Wholeissue_52_1-2.pdf#page=17)
· [Martin Gardner’s account](https://www.wkbpic.com/wkbx/SA/1973/1973-01-01.pdf#page=112)

For Quarto v5, apply `quarto-v4.patch` to the [pinned v4 package][quarto-v4].
Extract the UI code and instructions as `ui.js` and `ui_instructions.txt`.
Serialize the declarative UI without `ui_code` as `presentation.json` and
the seven authored translations as `translations.json`. Use sorted,
two-space UTF-8 JSON, end each file with a newline, and apply `patch -p1`.
The board shows the current action and the piece to place. Outlined pool
pieces can be handed over. The board marks the last placement and winning
squares. Standard rows, columns and diagonals win automatically.

[quarto-v4]: https://buildplay.fun/games/28d4c330-0bea-4144-9bd0-1d6c30e519b9/versions/4

For Ludus Latrunculorum v10, apply `latrunculi-v9.patch` to the pinned v9
package's `ui.js` and `ui_instructions.txt`, and its boards, piece types,
strings, viewport and translations as sorted two-space UTF-8 JSON with
trailing newlines. Tap a highlighted soldier and then a marked square to
play the slide. Tap the selected soldier to clear the selection.

For Ludus Latrunculorum v9, apply `latrunculi-v8.patch` to the pinned v8
authoring package's `ui.js` and sorted two-space UTF-8 `piece_types.json`.
Movable soldiers have a dark green outline. Purple distinguishes the selected
soldier and the staged destination. Each destination retains its full-square
tap area and coordinate for assistive technology.

For Ludus Latrunculorum v8 (`e823fd3f-35e9-42f4-b758-4c6c88db4ecd`), export
the authoring package pinned at v7. Write the server code, UI code, rules and
UI instructions to `server.js`, `ui.js`, `rules.txt` and `ui_instructions.txt`.
Serialize the UI boards, piece types, strings and viewport, the approved examples
and schemas (`unit_tests.json`), the seven authored translations and the
`all_state_public` flag as sorted two-space UTF-8 JSON. End each file with a
newline, apply `latrunculi-v7.patch` with `patch -p1`, and restore those fields.

The compact board shows the active side, both soldier counts, legal slides,
the selected destination, the last move and captured squares. It explains why
the game ended and shows the final result. A forfeit clears the active turn and
reports the winner. BuildPlay uses the Museum Quintana setup and capture rules
with a 12-move limit without a capture. The side with more soldiers at that
limit wins, and equal counts draw. Public pass-and-play starts directly on the
board.
[Published v7](https://buildplay.fun/games/e823fd3f-35e9-42f4-b758-4c6c88db4ecd/versions/7)
· [Ludii's Museum Quintana ruleset](https://ludii.games/variantDetails.php?keyword=Ludus+Latrunculorum&variant=536)
· [Locus Ludi's Seneca and Piso reconstructions](https://locusludi.ch/wp-content/uploads/2022/08/LUDUS-LATRUNCULORUM_rules_GB.pdf)

For Crosswind Cove v2, apply `crosswind-cove-v1.patch` to the authoring
package pinned at [v1][crosswind-v1]. Extract `server.js` and `ui.js` from
`server_code` and `declarative_ui.ui_code` with a single trailing newline.
Serialize the rest of `declarative_ui` as `presentation.json`, plus
`unit_tests.json` and the seven authored translations as `translations.json`.
Use sorted, two-space UTF-8 JSON with a trailing newline and apply `patch -p1`.
The chart identifies the active crew, numbers the islands and retains the last
action. Equal top scores report a shared win to the platform. The original
two-to-four-crew, ten-round sailing and trading rules are unchanged.

[crosswind-v1]: https://buildplay.fun/games/a5de3b29-f0e8-49cc-adcb-000b02097a79/versions/1

For Mehen v13, apply `mehen-v12.patch` to the authoring package pinned at
v12 (`da9757af-4ab4-4e8e-88ae-eb06f1cec5b5`). Extract the server and UI code
and UI instructions as `server.js`, `ui.js` and `ui_instructions.txt`.
Serialize the UI's boards, piece types, strings and viewport, the approved
examples and schemas (`unit_tests.json`), and the seven authored translations
as sorted, two-space UTF-8 JSON. End each file with a newline and apply
`patch -p1`.

Both player rows show each piece's location and progress. Highlighted cards
show the destination and play that move in one tap. The coil marks the last
landing, with capture and bounce feedback. Finished pieces stay safe at the
head and the safeguard settles on the 150th accepted move. The two-player
three-piece race, bounce rule and automatic casting are the existing BuildPlay
variant. The [publisher's simple reconstruction][mehen-simple] also races to
the head; the [Egypt Exploration Society][mehen-ees] presents a reconstruction
with a return journey and lions. Neither source establishes the ancient rules.

[mehen-simple]: https://c.tabletopia.com/games/hyena/rules/mehen-eng/en
[mehen-ees]: https://www.ees.ac.uk/resource/games-in-ancient-egypt.html

For Gomoku v8, apply `gomoku-v7.patch` to the authoring package pinned
at v7 (`da303ede-4a34-4176-a2a6-6bd4ba444a96`). Extract `server.js`,
`ui.js` (the package's `ui_code`), `rules.txt`, and `ui_instructions.txt`
as text. Serialize boards, piece types, strings, viewport, approved examples
and schemas (`unit_tests.json`), and the seven authored translations as
sorted, two-space UTF-8 JSON. End each file with a newline and apply
`patch -p1`. Add the resulting `motion.json` to the UI package.

The 9×9 board marks legal intersections, the active color, the latest stone
and every stone on each winning line formed by the final move. Coral starts.
Either side wins with five or more in a row in any direction along a row,
column or diagonal. A filled board without a winner is a draw.
[Gomocup freestyle rules](https://gomocup.org/detail-information/) ·
[Allis et al., Go-Moku and Threat-Space Search](https://renju.se/rif/proof/Go-Moku.pdf)

For Reversi v7, apply `reversi-v6.patch` to the authoring package pinned
at v6 (`d8f87443-1508-4696-9aef-3d2ff285bbe9`). Extract the server code and
UI code as `server.js` and `ui.js`, and the UI instructions as
`ui_instructions.txt` with a trailing newline. Serialize boards, piece types,
strings, viewport, unit tests and the seven authored translations as sorted,
two-space UTF-8 JSON with a trailing newline. Add the new motion settings
from `motion.json` to the UI package. The square board marks legal placements,
the last disc and its flips. It shows both scores, the active color, forced
passes and the final result. The [World Othello Federation rules][reversi-rules]
match BuildPlay's fixed opening, automatic forced pass and disc-count
outcome, with Coral and Mint as the two seat colors.

[reversi-rules]: https://www.worldothello.org/about/about-othello/othello-rules/official-rules/english

For Toguz Korgool v8, apply `toguz-korgool-v7.patch` to the authoring
package pinned at v7 (`81721e8f-747f-4815-9d9f-d86d224b2892`). Extract
`server.js`, `ui.js` and `ui_instructions.txt` as text. Serialize the UI's
assets, boards, piece types, strings and viewport, plus the approved examples
and schemas, seven authored translations and public-state flag, as sorted,
two-space UTF-8 JSON. The board identifies both kazans and the active seat,
previews the last drop and records the last sow, capture and result.
Pass-and-play opens directly on the public board. The computer accounts for
the final sweep when choosing a move. The 600-move limit and sweep remain
as specified by the published BuildPlay rules.
Apply `toguz-korgool-v8-tutorial.patch` afterward to the sorted two-space
UTF-8 `tutorial.json` and `translations.json`. This metadata update explains
the single-ball move, tuz restrictions, end-of-game sweep and draw.

For Guess Who v13, apply `guess-who-v12.patch` to the authoring package pinned
at v12 (`3edeeff4-d411-4ed6-b6f3-4f38ae235492`). Extract the server and UI code,
rules and UI instructions as text. Serialize the boards, piece types, strings,
viewport, approved examples and schemas, and seven authored translations as
sorted, two-space UTF-8 JSON. Decode the face assets to
`portraits/face_<index>.svg` and add line breaks between adjacent SVG tags.
After applying the patch, remove those line breaks and re-encode the SVGs into
their original asset entries. The repair keeps each seat’s latest clue on
its board, clarifies legal guesses and reveals the target at the end. The
rules report the winner or draw separately from token settlement.

For Kings in the Corner v4, export the pinned authoring package. Extract
`server.js`, `ui.js`, `rules.txt` and `ui_instructions.txt` as text. Serialize
the boards, piece types, viewport, strings, approved examples and schemas
(`unit_tests.json`), and seven authored translations as sorted, two-space UTF-8
JSON. Apply `kings-in-the-corner-v4.patch` to build v5. The repair adds seeded
deals, side-king transfers, and draws after consecutive empty-stock passes.
The board marks legal cards and piles, shows whose turn it is, and keeps the
previous action visible. BuildPlay uses the two-player draw-at-end variant
described by [Pagat](https://www.pagat.com/layout/kingscorners.html).

For Ouk Chatrang v8, apply `ouk-chatrang-v7.patch` to the authoring package
pinned at v7. Extract the server and UI code and the UI instructions as text.
Encode the boards, motion, piece types, strings, viewport, unit tests, seven
authored translations and public-state flag as sorted, two-space UTF-8 JSON.
The patch marks legal moves and check, keeps the previous move visible,
and shows honour counts and the reason a match ended. The published opening
jumps, promotion rank and automatic honour rules are retained.

For Hex v6, apply `hex-v5.patch` to the authoring package pinned at v5
(`23d06957-0e6e-4845-a187-64209e17e6e6`). Extract the UI code as `ui.js`
and the UI instructions as `ui_instructions.txt`. Serialize the UI's assets,
boards, piece types, strings and viewport, plus the seven authored translations,
as sorted, two-space UTF-8 JSON. After applying the patch, base64-encode
`hex-board.svg` as a `data:image/svg+xml;base64,` URI and put it in
`assets.hex_board.uri`. The board shows the fixed goals, legal cells, last
placement and winning chain for the existing 7×7 game with no opening swap.

For Twelve Men's Morris v8, apply `twelve-men-s-morris-v7.patch` to the
authoring package pinned at v7 (`f8845bc0-a552-491f-b2ef-abbd7582246a`).
Extract the server and UI code as `server.js` and `ui.js`, and the UI
instructions as `ui_instructions.txt`. Serialize the UI's boards, motion,
piece types, strings and viewport, plus the approved examples and schemas
(`unit_tests.json`) and seven authored translations, as sorted, two-space UTF-8
JSON. The board uses shared graph cells for its lines and touch targets. The
repair shows the active player, reserves, legal captures, previous move and
result. It preserves diagonal mills, capture protection, three-piece flying,
the full-board draw and BuildPlay's 40-turn capture-free draw.

For v9, apply `twelve-men-s-morris-v8.patch` to v8's `all_state_public.json`.
The board, reserves, turn and move history are public to both players, so
pass-and-play starts directly on the board and skips privacy handoffs.

For Mastermind v6, apply `mastermind-v5.patch` to the authoring package
pinned at v5 (`71f8e799-e946-4c85-9c0f-ab113778da95`). Extract the UI code
as `ui.js` and instructions as `ui_instructions.txt`. Serialize the UI's
boards, piece types, strings and viewport, plus the seven authored
translations, as sorted, two-space UTF-8 JSON. The board offers four empty
editable slots, a numbered palette, separate feedback counts, and a named
turn and winner. The [publisher's rules][mastermind-rules] describe the
four-peg, six-color code with repeats and two kinds of feedback. BuildPlay
plays one round with fixed roles, automatic black/white feedback, and a
ten-guess limit.

For Mastermind v7, apply `mastermind-v6.patch` to v6's `ui.js`. Only the
draft slots and palette colors accept board taps. The secret row, guess
history and feedback counts remain available as display elements.

For Mini Mastermind v2, export [pinned v1][mini-mastermind-v1] as `ui.js`,
`presentation.json` without `ui_code`, and `translations.json` without
synthesized English. Use `text.json` for `rules`, `ui_instructions` and
`tutorial`, taking their values from `game_logic_rules`, `game_ui_rules`
and the two tutorial fields. Use sorted, two-space UTF-8 JSON with LF
endings and final newlines. Apply `mini-mastermind-v1.patch` with
`patch -p1`. The authored package is `games/declarative/mini_mastermind.json`.

The [Hasbro rules][mastermind-rules] describe repeat colors and both kinds
of feedback. Mini Mastermind uses a shared computer-generated code of three
pegs from four colors, one to four players, and eight attempts per player.
The board highlights the next empty slot, allows editing before submission,
and shows both feedback counts, remaining attempts and the revealed code.
The instructions distinguish solo loss from a multiplayer draw.

For Mini Mastermind v3, apply `mini-mastermind-v2.patch` to `ui.js` from
[pinned v2][mini-mastermind-v2]. Long display names are shortened to fit
the turn banner and the name column without covering the pegs.

[mini-mastermind-v1]: https://buildplay.fun/games/96432788-fdba-40d1-b9d9-51b7bda304fa/versions/1
[mini-mastermind-v2]: https://buildplay.fun/games/96432788-fdba-40d1-b9d9-51b7bda304fa/versions/2
[mastermind-rules]: https://www.hasbro.com/common/documents/430e4f3f6bfd10148a8ef35124427085/E0A7EB4950569047F5C0080A51F685F8.pdf#page=2

For Conquian v7, apply `conquian-v6.patch` to the authoring package pinned
at v6 (`830f4b4e-7a8e-4600-ad9e-06866c125f9b`). Extract `server.js`,
`ui.js`, `rules.txt` and `ui_instructions.txt` as text. Serialize boards,
piece types, strings, viewport, approved examples and schemas
(`unit_tests.json`), and the seven authored translations as sorted,
two-space UTF-8 JSON. The repair shows both players’ melds and progress,
highlights legal card actions, and reports the last play and result.
Deals use the match seed. Runs use a low Ace and put Jack after 7.
The existing offer-and-pass flow and fixed meld groups are preserved.

For Conquian v8, apply `conquian-v7.patch` to v7’s `ui.js` to keep the
seat panels, stock and empty slot read-only.

The [match outcome catalog](match-outcomes.json) records the pinned source and
terminal result rule for each candidate. `tools/update_game_outcomes.py`
generates the server-code edit, verifies its version, and submits it through
the browser audit and PATCH API. Poker reports completion without naming a
match winner.

For Splendor v4, export `server_code` from
[pinned v3](https://buildplay.fun/games/56db43a3-4ec6-4707-aa76-cdc53c46cf5f/versions/3)
as `server.js` and apply [the outcome repair](splendor-v3-outcome.patch)
with `patch -p1 --fuzz=0`. The terminal response reports a win, draw, or
solo defeat using the existing standings and tiebreaker.

For Splendor v5, export `server_code` and `declarative_ui.ui_code` from
[pinned v4](https://buildplay.fun/games/56db43a3-4ec6-4707-aa76-cdc53c46cf5f/versions/4)
as `server.js` and `ui.js`. Write the other declarative UI fields to
`presentation.json` and the seven authored locales to `translations.json`.
Use sorted, two-space UTF-8 JSON and one final LF per file. Apply
[the repair](splendor-v4.patch) with `patch -p1 --fuzz=0`.

The compact board names the active seat and highlights legal purchases,
reservations, discards and noble choices. Gem selections show the exact
colors chosen, and the board shows final-round and shared-victory status.
The forced pass still resolves a qualifying noble, and match stakes settle
to active human seats. BuildPlay keeps the base game for two to four seats
and its solo game against a built-in opponent.
[Space Cowboys rulebook](https://cdn.svc.asmodee.net/production-asmodeeca/uploads/2022/01/SCSPL01EN_SPLENDOR_RULES_LIGHT.pdf)

| Game | Base version | Game ID |
| --- | --- | --- |
| Beat the Landlord | 5 | `096152e8-296d-49cc-b662-23a006f7c2ce` |
| Chaupar | 8 | `ce9a2d4d-3bfd-46e0-94ce-f9d4ae10e500` |
| Balut | 6 | `42bd63dd-baad-43b8-a354-c6d9b5d2e0be` |
| Bunco | 7 | `ea7b11a5-0b81-488e-9fff-6b897e608bf9` |
| Six-Card Golf | 6 | `916e927b-0e8a-4831-b248-6a2a91208370` |
| Queendomino | 4, 5 | `3d1ada9c-dadc-4f27-a024-e696c71b7e9e` |
| Through the Desert | 6 | `84575973-a2e7-480b-8087-d6e6cb6b4979` |
| Tsuro | 5, 6 | `1a9ff178-2195-48ef-9b43-b14197d37abd` |
| Lantern Trails | 3 | `eb74d08e-b6a0-4986-8301-5dbad509378d` |
| Senet | 4 | `5292ce7b-b39c-4a1c-a652-473a1e5a5881` |
| Sittuyin | 4 | `05029c9d-c266-426e-b96c-b6dac311d90c` |
| Uno | 5 | `b167b753-0bde-4ce8-960b-063b658bcce4` |
| Checkers | 3 | `04aad4ba-8cf6-4dd5-8d65-9dead4dab5ee` |
| Checkers fade | 4 | `04aad4ba-8cf6-4dd5-8d65-9dead4dab5ee` |
| Tic-Tac-Toe | 4 | `3a3c1981-77a3-4fc4-83c5-a37ff604c240` |
| Poker | 4 | `52558ab7-e15e-4295-832a-31088ccd2ad1` |
| Battleship | 3 | `c0db7c63-6643-4643-91c6-c22f4f0a0ced` |
| Chess | 5 | `5ceeb4a4-da2f-4218-884e-d485968d9c78` |
| Chess | 6 | `5ceeb4a4-da2f-4218-884e-d485968d9c78` |
| Chess | 9 | `5ceeb4a4-da2f-4218-884e-d485968d9c78` |
| Alhambra | 5 | `7f8dde79-ad30-4047-a9fa-9616b410c5df` |
| Alhambra | 6 | `7f8dde79-ad30-4047-a9fa-9616b410c5df` |
| Carcassonne: The River | 3 | `7490fc55-5f88-4c05-ac55-f976b024555b` |
| Clue Master Detective | 3 | `440d928a-1ea4-4725-b791-3a3fb2f8c0b2` |
| Uno | 6, 8 | `b167b753-0bde-4ce8-960b-063b658bcce4` |
| Farkle | 6, 7 | `7ef98cb4-dc49-462e-8141-42d725910de4` |
| Mexican Train | 4 | `97ac7f0f-5566-4f80-96fb-6d14001e1a50` |
| Pig (30 points) | 4, 5 | `e88b208a-a60f-47f2-954e-84fb2e03985a` |
| Pig (100 points) | 4 | `4cf1f12c-70ff-4a41-9df0-d4758a59b84b` |
| Codenames | 3, 7, 8 | `43c459a8-10f6-42ff-a147-32a16eb1d916` |
| American Mahjong | 4 | `8c2b39bd-b75c-4178-93fd-52a5f09af0f2` |
| American Mahjong (printed house card) | 6 | `8c2b39bd-b75c-4178-93fd-52a5f09af0f2` |
| American Mahjong (play and rack) | 6 | `8c2b39bd-b75c-4178-93fd-52a5f09af0f2` |
| American Mahjong (discard history and winning line) | 7 | `8c2b39bd-b75c-4178-93fd-52a5f09af0f2` |
| Monopoly City | 4, 6 | `1a94829a-e417-4c3f-b344-c6581412dcb7` |
| Alquerque | 7, 8 | `ed313b19-3bb0-45b9-906a-e119e5456fe7` |
| Mu Torere | 7, 8 | `dfe6fffd-d226-4e73-ab59-7e76d3700631` |
| Quarriors! | 4, 5 | `466f4538-0022-4296-b006-b4a1002b559a` |
| Quoridor | 2, 6 | `9edbc3e1-03d3-4a05-9861-ad64372bd133` |
| Yut Nori | 4, 8 | `d6b9ecb6-957f-4d1f-8d50-f999faf91047` |
| Shatranj | 4 | `69f949b3-80f8-4022-824a-19957dc2cbad` |
| Tantrix | 2, 5 | `d823dfb0-7629-40f4-8ac2-25e2251a0b89` |
| Junqi | 3 | `f39c5a1c-99cd-4e45-abf0-2c396dd18972` |
| Elder Sign | 4 | `b3d83492-de21-4487-8ce3-27e8d5bd66a2` |
| Samurai | 3, 6 | `6ab87318-7e51-495c-981e-5de9065fc290` |
| Banqi | 4, 5, 6 | `4d5a12b7-ff99-4b8a-890f-aea9315edd4f` |
| All Fives | 4, 7, 8 | `c7d6cbeb-e209-4260-a1b5-fcb0cf14ed0e` |
| Guandan | 3, 5 | `50ebb440-5eda-4cd8-85f2-c171e28f8e88` |
| Chaturaji | 4 | `afd0bcc9-a810-4347-a7b3-6e6bb73e38e4` |
| Dara | 4, 7 | `a3d6d097-216d-4c8e-aa8c-16cc3d8c2d10` |
| Parcheesi | 4, 8 | `cfc7c8bd-ce8f-4399-a6ab-f51237f438d0` |
| Ouk Chatrang | 4, 7 | `c867fdb8-3f5c-449d-a438-708e82a99613` |
| Jungle | 6, 8 | `b2fd2252-182a-4946-b61f-e687acb2b825` |
| Janggi | 4 | `544109aa-ca2e-4ee3-b057-8d6165708992` |
| Shatar | 4 | `a80478f8-b0be-4a4a-96aa-fbb5a3427c4c` |
| Craps | 6 | `cb76dfc6-a1a9-4a2a-9d0c-b978d9bad2d8` |
| Chu Shogi | 4, 6, 7 | `90645e1d-9893-4502-a489-f3a448e22eaf` |
| Chaturanga | 6, 7 | `578a73cd-2ba0-4da5-bc14-6fb233fe6a70` |
| Makruk | 6, 8 | `06970fa5-bfbe-47d8-8adb-0735ea322f64` |
| Poker | 5 | `52558ab7-e15e-4295-832a-31088ccd2ad1` |
| Poker | 6 | `52558ab7-e15e-4295-832a-31088ccd2ad1` |
| Kismet | 4 | `75023fd2-244e-4386-bab7-ed69a743e660` |
| Whist | 7 | `495cfc33-148a-4ffd-98e7-14b0a494bc52` |
| Hearts | 5 | `c5ef8730-9876-4874-8a4d-0cf4065d5a9c` |
| Spades | 3 | `bd529179-8b31-4710-ae50-75e66a48d8b0` |
| Connect6 | 7 | `ab31bf7f-484a-43bc-826d-386b496e921f` |
| Call Bridge | 5, 7 | `9bfbf1d3-1138-44e6-a937-7bf7dc281bbf` |
| Hong Kong Mahjong | 7, 8, 9 | `db333716-cdc9-442f-aa4d-6e2f3899ffbd` |
| Riichi Mahjong | 5, 7, 8 | `e370e114-3822-4aa3-b760-f84b89f651f5` |
| Azul | 1 | `881012c7-c713-4dba-a617-0f7d9b82a48f` |
| Boggle | 2 | `7ef83fe8-54d9-4e5b-aedc-3a22ea3a7bae` |
| Catan | 5 | `eef4cdd2-ab5a-4e00-a3c9-9e801e7239c9` |
| Catan | 6 | `eef4cdd2-ab5a-4e00-a3c9-9e801e7239c9` |
| Catan | 12 | `eef4cdd2-ab5a-4e00-a3c9-9e801e7239c9` |
| Catan | 13 | `eef4cdd2-ab5a-4e00-a3c9-9e801e7239c9` |
| Blackjack | 3 | `a51c6c5b-30f4-46b4-b061-0621ff598588` |
| Kings in the Corner | 2, 4 | `dc5b8251-0b49-466f-b503-babaea9cfa78` |
| Splendor | 2 | `56db43a3-4ec6-4707-aa76-cdc53c46cf5f` |
| Zendo | 3, 5 | `a389a6e9-c04e-4ec3-a41a-4a7876108bb7` |
| Generala | 5, 8 | `00d3e5dd-95b6-4972-abf3-f9da0f7d6982` |
| Uckers | 5, 7 | `356fb234-ea98-4051-a8b4-cac28b91f8af` |
| Matador | 4, 6 | `d80987cb-cda0-4861-97ee-e294dded92c1` |
| Patolli | 5 | `b3ed58bc-d084-409d-b8d7-1a8a905fd222` |
| Royal Game of Ur | 5 | `c147e88e-6922-4044-8d99-90d48709022b` |
| Zombie Dice | 5 | `1da3b140-022d-43d5-961f-3e44fd8dcd41` |
| Star Wars: Destiny | 5, 7 | `035dea3e-2234-4b3d-b689-87d253075573` |
| Fives and Threes | 4 | `7f433ce2-5af1-4d8a-b7b1-f447b3e8a872` |
| Sniff | 5 | `caf68880-25a8-45b7-b109-19426ebec7b0` |
| Metro | 3 | `661b2b16-acb2-4923-aaf8-abd3f58c558e` |
| Metro | 5, 6, 7 | `661b2b16-acb2-4923-aaf8-abd3f58c558e` |
| Karuba | 3 | `6c7f8716-06ca-42d2-9691-061e81fa14bd` |
| Twelve Men's Morris | 5 | `f8845bc0-a552-491f-b2ef-abbd7582246a` |
| Go Fish (Declarative) | 2 | `6d9d0269-1e83-4d38-9529-6735e6eb1919` |
| Go Fish (Alternate Edition) | 5 | `6d9d0269-1e83-4d38-9529-6735e6eb1919` |
| Go Fish | 6, 7 | `9449f538-4042-4a0a-a961-c1acb29f4ab5` |
| Block Dominoes | 4 | `2ffcbf31-e894-4cf7-a59e-8d49924c53fb` |
| Brazilian Draughts | 3 | `2d9e678c-9315-4263-b1c6-02db2658b758` |
| Sittuyin | 6 | `05029c9d-c266-426e-b96c-b6dac311d90c` |
| Sittuyin | 8 | `05029c9d-c266-426e-b96c-b6dac311d90c` |
| Sittuyin | 9 | `05029c9d-c266-426e-b96c-b6dac311d90c` |
| Senet | 5 | `5292ce7b-b39c-4a1c-a652-473a1e5a5881` |
| Alhambra | 9 | `7f8dde79-ad30-4047-a9fa-9616b410c5df` |
| Alhambra | 11 | `7f8dde79-ad30-4047-a9fa-9616b410c5df` |
| Alhambra | 12 | `7f8dde79-ad30-4047-a9fa-9616b410c5df` |
| Alhambra | 13 | `7f8dde79-ad30-4047-a9fa-9616b410c5df` |
| Take-away Nim | 4 | `ff4a4668-8ec4-4274-b2d3-508cc64b282c` |
| Nim | 8 | `56bc0171-f7f5-4a54-bf43-97b798a32d8f` |
| Domineering | 4 | `a5275b2a-5fab-4d10-ad98-722537e06f94` |
| Shut the Box | 6, 8, 9 | `6f5251ee-c77b-4273-9c96-3768895698ee` |
| Ship, Captain, and Crew | 5, 7 | `4e0269b3-aab1-431d-b0da-cfd04c94a0f6` |
| Connect Four | 7, 9 | `e299b14e-480d-44f3-8132-74282a46cebc` |
| Perudo | 5, 8 | `bab54337-6139-4f65-9c98-19574479e187` |
| Can't Stop | 7, 9, 10 | `429b0515-1cbe-4cd0-9519-e6a0242bec43` |
| Rumis | 6 | `c5b9bbc7-9aa1-4df3-a80f-c07dc6013ad9` |
| The Crew: The Quest for Planet Nine | 5 | `cd21eabe-2948-4a55-ba5e-306b1fb70235` |
| Go 9×9 | 1 | `2eae798e-0107-4bfb-b215-5e4568dd1162` |
| Go 13×13 | 1 | `ffa5bba8-5996-48ca-87af-27d26919ef04` |
| Snakes and Ladders | 5, 6 | `d01a55a5-c2d9-4f97-b727-efebdbe518f9` |
| Yacht | 6 | `6823fc51-6d53-4cd9-aa72-61c370b42d26` |
| Cee-lo | 6, 9 | `d5abb712-1eff-464a-9d1c-2dc4e9d1c15a` |
| Drop Dead | 6 | `e637920c-25cf-496a-8385-ea5412d937bd` |
| Chaturaji | 6, 8 | `afd0bcc9-a810-4347-a7b3-6e6bb73e38e4` |
| Junqi | 5, 7 | `f39c5a1c-99cd-4e45-abf0-2c396dd18972` |
| Senet | 6 | `5292ce7b-b39c-4a1c-a652-473a1e5a5881` |
| Crownfields | 3, 4, 5 | `3aa17272-bb44-48a2-8396-f59b3fe66304` |
| Crazy Eights | 4 | `af765df8-d2c2-4074-959d-dbd1a6f0c621` |
| Dots and Boxes | 6, 7 | `ee37f000-e93c-4454-ae5b-32bc0d215ab0` |
| Dots (Kropki) | 5, 6 | `9dc613de-a407-4699-9500-6bc1c1c88554` |
| Aggravation | 6 | `51ac3ade-c79d-4e17-a57e-1d087c50453f` |
| Chickenfoot | 5 | `bd04e481-919c-4a25-8f17-81921e5d5fbf` |
| Chickenfoot | 6 | `bd04e481-919c-4a25-8f17-81921e5d5fbf` |
| Machi Koro | 7, 8 | `6c4e11ef-4ada-4fd4-b611-41b4441b6242` |
| Dominion: Intrigue | 3, 4 | `da81c5be-d96a-45f4-9d0c-565ea248db9b` |
| Kismet | 6 | `75023fd2-244e-4386-bab7-ed69a743e660` |
| Kismet | 8 | `75023fd2-244e-4386-bab7-ed69a743e660` |
| Memory pairs | 4 | `5cb0e5e5-6583-404f-b5e4-a0c70d396873` |
| Rummy 500 | 6, 7, 8 | `d340f1d1-31b3-4bde-b5f5-2d10c4a0591d` |
| Old Maid | 3, 4 | `22c1e198-40dc-414f-b51c-054809ccad52` |
| Elder Sign | 6, 7, 9 | `b3d83492-de21-4487-8ce3-27e8d5bd66a2` |
| Joking Hazard | 5 | `6c3f56da-2fb8-4f5c-925b-8f71131d5454` |
| What Do You Meme? | 4, 5 | `1a265560-3e73-4efb-ad9b-c6e2e6ed48f7` |
| Mia | 7 | `3903561a-7257-4d5a-8786-a547dcb420ee` |
| Guess Who | 11 | `3edeeff4-d411-4ed6-b6f3-4f38ae235492` |
| Crazy Eights | 5, 6, 7 | `af765df8-d2c2-4074-959d-dbd1a6f0c621` |
| Dominion: Prosperity | 7, 8 | `66859bb0-89fa-408f-aed3-3aab01eacb6a` |
| Blackjack | 5, 6, 7 | `a51c6c5b-30f4-46b4-b061-0621ff598588` |
| Sebastopol | 4, 5 | `f06011b5-3444-4a20-af9d-83eac8d9de25` |
| Sergeant Major | 6, 7 | `1659e2f4-64da-4001-b57d-83f38ae1f909` |
| Ingenious | 5, 6, 7 | `fd0d9e26-e912-4777-a13d-d03a30f7ab24` |
| Ticket to Ride: Europe | 5 | `12cf77d0-60a9-4e88-8ce3-e59b2dcba445` |
| Michigan | 4, 5 | `670808aa-199f-4c78-9790-61ca5d33a02f` |
| War | 4 | `12f59de6-21d0-4d89-a6ab-3c50345d5b68` |
| Roll for the Galaxy | 5 | `9811c396-3166-4945-9754-a6bc7749354d` |
| Dobble | 4 | `671462d7-06f3-4793-9cd0-0d41d00a24d8` |
| Bingo | 5, 6 | `19caa9ef-9bcf-46c4-8d3f-02fd160f13a1` |
| Greed | 4 | `666416d0-a5e9-4eea-8bd7-7ed3fe0a58ed` |
| Pedro | 5, 6 | `8cb79485-9d6e-4dcd-8ca9-4a89499b1149` |
| Scattergories | 4 | `ce92cc27-6aa1-4ea3-8432-ce3d9cc89ff9` |
| Court Piece | 5, 6 | `2fe3cc92-540f-4096-92c4-ced7877f4d35` |
| Texas 42 | 5 | `7b3a7298-e909-4dde-af22-6a57551ab9b9` |
| Love Letter | 6 | `ba21b9ca-1a64-4805-978c-4c39aa9467a5` |
| King of New York | 4 | `62abade0-90f9-4e59-9673-9c3db6f60a3f` |
| Clue Master Detective | 6 | `440d928a-1ea4-4725-b791-3a3fb2f8c0b2` |
| Spirit Island: Branch & Claw | 2 | `c06a9726-1f3d-49ba-a734-fb97dc3c12d8` |
| Sungka | 7 | `49b3a3f1-ebd1-43d2-ae79-f8cbcc54a3c9` |
| Ubongo | 3 | `b85fa4c1-70e6-410c-9e09-c99f8557a065` |
| Dice Throne | 4 | `ae0341d0-c1c5-4c2f-a6f4-a14f7fde0297` |

To reproduce a repair, export the base package and write
`declarative_ui.ui_code` to `ui.js`. For Senet, also write `server_code` to
`server.js` and serialize `unit_tests` to `unit_tests.json` as UTF-8 JSON with
two-space indentation and a trailing newline. For Checkers, write the first
image’s SVG to `cover.svg`. For Tic-Tac-Toe, serialize
`declarative_ui.piece_types` to `piece_types.json` and the
`all_state_public` field to `metadata.json`.

For Tic-Tac-Toe v7 (`3a3c1981-77a3-4fc4-83c5-a37ff604c240`), extract
`server.js`, `ui.js`, and `ui_instructions.txt` from the pinned authoring
package. Serialize the boards, piece types, strings, viewport, approved examples
and schemas (`unit_tests.json`), and seven authored translations as sorted,
two-space UTF-8 JSON. End each file with a newline and apply
`tic-tac-toe-v7.patch` with `patch -p1`.

The compact board shows whose turn it is, highlights legal squares, marks the
latest placement, and outlines every completed winning line. The board names
the winning mark or shows a draw to players and spectators. BuildPlay keeps
the classic two-player 3×3 game with X first, including a win on the ninth
placement when the last square completes a line.
[Exploratorium rules](https://annex.exploratorium.edu/brain_explorer/tictactoe.html)
· [UC Berkeley GamesCrafters rules](https://gamescrafters.berkeley.edu/games/software.php?game=tictactoe)

For Samurai v6, export the authoring package and write `server_code`,
`declarative_ui.ui_code`, and `ui_instructions` to `server.js`, `ui.js`, and
`ui_instructions.txt`. Export the presentation's `boards`, `piece_types`,
`strings`, and `viewport`, plus the authored `translations`, `tutorial`, and
`unit_tests` to their respective JSON files with sorted keys, two-space
indentation, and a trailing newline. The repair preserves BuildPlay's
nine-site variant, based on the
[Fantasy Flight Games rules](https://images-cdn.fantasyflightgames.com/filer_public/58/58/5858c0b8-3ceb-49ab-880e-565e9c4eaadc/kn26_rulebook.pdf).
For the Dots and Boxes and Blackjack results patches, extract
`declarative_ui.strings` to `strings.json` and the authored translations
to `translations.json`. Sort object keys for these two files and omit the
synthesized English translation.
For Dots and Boxes v7, extract the pinned server and UI JavaScript, rules and
UI instructions. Serialize the boards, viewport, piece types, strings, existing
unit-test examples, and seven authored translations as sorted JSON. The repair
publishes as v8 and keeps the nine-box grid, two to four seats, and draws on a
tie for first. [ThinkFun's rulesheet](https://legacy.thinkfun.com/wp-content/uploads/2015/10/GameNightMats-EDU0001-DotsandBoxesChallenges.pdf)
documents the consecutive moves after claiming a box and the most-boxes win.

For Craps v6, export the pinned server and UI JavaScript, rules and UI
instructions as plain text. Serialize the named presentation fields, approved
examples and schemas, and seven authored translations as sorted JSON. The
repair publishes as v7. BuildPlay uses only the pass line, with starting
stacks of 100 chips, a rotating shooter and two rounds per player. The
[New Jersey Division of Gaming Enforcement rules](https://www.nj.gov/oag/ge/docs/Regulations/CHAPTER69.pdf)
describe pass-line settlement on the come-out roll and after a point is set.

For Dots v5, extract the server and UI JavaScript, rules and UI instructions as
plain text. Serialize boards, piece types, strings, viewport, the existing
unit-test examples and seven authored translations as sorted JSON. The repair
publishes as v6. [Zagram's rules](https://zagram.org/info/kropki-rules.en.html)
and [variants](https://zagram.org/info/kropki-variants.en.html) describe point
placement and encirclement scoring. BuildPlay uses an empty 7×7 grid for 2–4
players, permanent blocking, and no early stop.
For Dots v6, extract only the UI JavaScript. The patch adds a new
`motion.json` for `declarative_ui.motion` and publishes as v7. It uses a
nonblocking placement pulse so pass-and-play can advance immediately.
For Uno v8, sort JSON object keys, omit the synthesized English translation,
and extract the UI instructions as plain text.
For the other patches, extract the matching fields for the files listed in the diff.
Serialize JSON with two-space indentation and unescaped Unicode.
For Ubongo v3, extract the server and UI JavaScript and the plain-text UI
instructions. Export its named presentation fields, approved examples and
schemas, and seven authored translations as sorted JSON. The patch publishes
as v4. BuildPlay retains six turn-based puzzles and the largest single-colour
pile as the primary score, as in the [2005 Kosmos rules](https://tesera.ru/images/items/29817/Ubongo_rules.pdf).
For Clue Master Detective v6, use the published v5 authoring package as the base.
Export the server and UI code, rules and UI instructions as plain text, and
serialize the named presentation fields, tutorial, existing examples and schemas,
and the seven authored translations as sorted JSON with two-space indentation.
The [Winning Moves rulebook](https://winning-moves.com/images/ClueMD_Rules_2022A.pdf)
establishes deduction from the cards in the Case File. The BuildPlay variant uses
one action per turn, adjacent-room movement, and an automatic private reveal
from the first matching player. Its round limit and elimination win are retained.
For the Go, Snakes and Ladders, and Cee-lo patches, sort JSON object keys.
For Snakes and Ladders v6, omit synthesized English from the translations and
extract the rules and UI instructions as plain text.
When present, `rules.json` and `tutorial.json` are the authoring package's
`rules` and `tutorial` fields.
For Catan v12 onward, sort JSON object keys, use the authored translations without
English, and extract the rules and UI instructions as plain text.
For [Catan: Traders & Barbarians v1](https://buildplay.fun/games/ddf64729-967d-43a0-999c-a21a8dec0e2a/versions/1),
export `server.js`, `ui.js` and `ui_instructions.txt` as text. Serialize
`boards`, `piece_types`, `strings`, `viewport`, the existing approved examples
and schemas (`unit_tests.json`), and the seven authored translations as sorted,
two-space-indented UTF-8 JSON. End each file with a newline and apply
[`catan-traders-and-barbarians-v1.patch`](catan-traders-and-barbarians-v1.patch)
with `patch -p1` to build v2. The BuildPlay variant keeps its two to four seats,
ring board, instant wagon deliveries, barbarian raids on 7, and 10-point goal
with a 50-turn cap. Bank trades now end the turn, and wins and ties are reported
to the platform. The board highlights affordable placements, shows the trade
sequence, and labels production and player scores.
[CATAN's expansion overview](https://www.catan.com/traders-barbarians) describes
the tabletop campaign and its wagon delivery scenario.
For the Sergeant Major patches, sort JSON object keys and extract the rules and UI
instructions as plain text. The complete current source is [Sergeant Major](../declarative/sergeant_major.json).
For the Ingenious patches, sort JSON keys and omit synthesized English from
the authored translations. Extract UI instructions, rules and description as
plain text. The v7 metadata patch applies after the v6 presentation repair.
For Connect Four v9, sort JSON object keys and omit the synthesized English
entry from `translations.json`. Extract the named UI fields from `declarative_ui`.
For All Fives v7 and v8, sort JSON keys. For v7, extract the server and unit test package.
For v8, extract the named presentation fields, the tutorial, and the authored translations
without synthesized English. Extract rules, description and UI instructions as plain text.
For the Aurora Stations v5 patch, sort object keys in the extracted board JSON.
For Sebastopol, sort the JSON keys, omit the synthesized English translation,
and write the description and UI instructions to `description.txt` and
`ui_instructions.txt`. The v4 patch updates the server and the existing authoring
examples. The v5 patch updates the table, tile faces and localized instructions.
For the Alhambra v11, v12 and v13 metadata patches, sort JSON keys and omit
the synthesized English translation from `translations.json`. Extract
`assets`, `boards`, `piece_types` and `strings` from `declarative_ui`.
Write `rules.txt` and `ui_instructions.txt` as plain text.
For Hong Kong Mahjong, sort JSON keys and extract the authored translations without English.
Extract the rules and UI instructions as plain text.
For Alquerque v7, extract `all_state_public` as JSON. For v8, extract the named
declarative UI fields, `ui.js`, `server.js`, and the plain-text `rules.txt`. Sort
JSON keys and omit synthesized English from the authoring translations.
For Mu Torere v7, extract `server.js` and `unit_tests.json`. For v8, extract
each named declarative UI field as JSON, its `ui_code` as `ui.js`, and the
three changed text fields as plain text. Serialize authoring translations
without the synthesized English entry. Use sorted JSON keys, two-space
indentation and literal Unicode for both patches.
For Quarriors!, sort JSON object keys and extract the corresponding authoring
fields. Use the seven authored languages for `translations.json`.
For Sittuyin v8, extract `server_code` to `server.js`. For v9, extract
`boards`, `viewport`, `piece_types`, and `strings` from `declarative_ui`
alongside `ui.js`. Sort object keys in its JSON files and omit the synthesized
English entry from the authoring translations.
For Codenames v8, extract UI instructions as plain text and sort JSON keys.
Omit the synthesized English translation.
For Blackjack v6 and v7, use the current [Blackjack source](../declarative/card-table/blackjack.json).
For the v7 diff, extract the named presentation fields, sort JSON keys, and omit
the synthesized English translation. Extract rules, UI instructions and description as plain text.
For Through the Desert v6, extract server and UI JavaScript, rules and UI instructions as plain text. Export the named presentation fields, unit tests and seven authoring translations as sorted, two-space-indented UTF-8 JSON.
For Tsuro v5, extract server and UI JavaScript, rules and UI instructions as
plain text. Export the named presentation fields, unit tests and seven authored
translations as sorted, two-space-indented UTF-8 JSON.
For Tsuro v6, extract the UI JavaScript, instructions, and named presentation
fields and translations in the same format.
For Lantern Trails v3, export the server and UI JavaScript, plain-text UI
instructions, the named presentation fields, unit tests and seven authored
translations in the same format. The full source is [Lantern Trails](../declarative/lanterntrails.json).
For Tantrix v6, extract server and UI JavaScript, UI instructions as plain text,
and the named presentation fields, unit tests, and seven authored translations
as sorted JSON.
For Farkle v6, extract server and UI JavaScript, rules and UI instructions as
plain text. Export the named presentation fields, unit tests, public-state flag,
and seven authored translations as sorted, two-space-indented UTF-8 JSON.
For Mexican Train v5, extract server and UI JavaScript, rules and UI instructions
as plain text. Export the named presentation fields, unit tests, and seven
authored translations as sorted, two-space-indented UTF-8 JSON.
For Crazy Eights v6, extract server and UI JavaScript, rules and UI instructions
as plain text. Serialize the named presentation fields, unit tests, tutorial
and seven authored translations as sorted JSON.
For Go Fish v6, extract server and UI JavaScript, rules and UI instructions
as plain text. Serialize the named presentation fields, unit tests and seven
authored translations as sorted JSON. For v7, extract the UI JavaScript
and sort the keys of `piece_types.json`.
For Balut v6, extract server and UI JavaScript and plain-text UI instructions.
Serialize the named presentation fields, unit tests and seven authored
translations as sorted JSON.
For Ticket to Ride: Europe v5, use the current [game source](../declarative/ticket_to_ride_europe.json).
Extract the server and UI JavaScript, description, rules and UI instructions as plain text.
Serialize the named presentation fields, unit tests and seven authored translations as sorted JSON.
For Dominion: Prosperity v8, extract the named presentation fields and seven authored
translations as sorted JSON. Extract UI JavaScript and UI instructions as plain text.
For Dominion: Intrigue v4, extract server and UI JavaScript, rules, and UI
instructions as plain text. Serialize the named presentation fields, existing
unit-test examples, and seven authored translations as sorted JSON.
For Michigan v4, extract server and UI JavaScript, rules and UI instructions as plain text.
Serialize the named presentation fields, unit tests and seven authored translations as sorted JSON.
For v5, extract only the UI JavaScript. The current package is [Michigan](../declarative/card-table/michigan.json).
For War, extract server and UI JavaScript, rules and UI instructions as plain text.
Serialize the named presentation fields, tutorial, unit tests and seven authored
translations as sorted JSON. The current package is [War](../declarative/card-table/war.json).
For Old Maid v4, extract server and UI JavaScript and plain-text UI instructions.
Serialize the named presentation fields, unit tests and seven authored
translations as sorted JSON. The current package is [Old Maid](../declarative/card-table/old-maid.json).

For Banqi v5, extract the server and UI JavaScript and plain-text UI
instructions. Serialize the named presentation fields, unit tests and seven
authored translations as sorted JSON. For Banqi v6, extract the UI JavaScript,
plain-text UI instructions, strings and seven authored translations in the same format.
For Chaturanga v7, extract the server and UI JavaScript and plain-text UI
instructions. Serialize the named presentation fields, tutorial, existing
unit-test examples and seven authored translations as sorted JSON.
For Roll for the Galaxy v5, extract the server and UI JavaScript and plain-text
UI instructions. Serialize the named presentation fields, existing unit-test
examples and seven authored translations as sorted, two-space-indented UTF-8 JSON.
For Carcassonne: The River v3, extract server and UI JavaScript and plain-text
UI instructions. Serialize boards, strings, viewport, unit tests and the seven
authored translations as sorted JSON.
For Dobble, extract server and UI JavaScript, rules and UI instructions as
plain text. Serialize boards, viewport, piece types, strings, the existing
unit-test examples and seven authored translations as sorted JSON.
For Six-Card Golf v6, extract server and UI JavaScript and plain-text UI
instructions. Serialize assets, boards, piece types, strings, viewport, unit
tests and seven authored translations as sorted JSON. The current package is
[Six-Card Golf](../declarative/card-table/six-card-golf.json).
For Queendomino v4, extract the server and UI JavaScript and plain-text UI
instructions. Serialize assets, boards, piece types, strings, viewport, unit
tests and seven authored translations as sorted JSON.
For Queendomino v5, extract only the UI JavaScript and sorted boards JSON.
For Bingo v5, extract the server and UI JavaScript, rules and UI instructions as
plain text. Serialize assets, boards, piece types, strings, viewport and the
seven authored translations as sorted JSON.
For Bingo v6, extract only the UI JavaScript and sorted piece types.
For Metro v5, extract the server and UI JavaScript, rules, and UI instructions
as plain text. Serialize the named presentation fields, the existing unit-test
examples, and the seven authored translations as sorted JSON.
For Metro v6, extract only the UI JavaScript.
For the Metro v7 tutorial edit, serialize the tutorial and seven authored
translations as sorted JSON from the version produced by the v6 patch.
For Greed, extract the server and UI JavaScript, description, rules, and UI
instructions as plain text. Serialize the named presentation fields, tutorial,
and seven authored translations as sorted JSON.
For Scattergories v5, extract the server and UI JavaScript, rules, and UI
instructions as plain text. Serialize the named presentation fields, tutorial,
and seven authored translations as sorted JSON. The full source is
[Scattergories](../declarative/scattergories.json).
For Chaturaji v8, extract the server and UI JavaScript, rules, and UI
instructions as plain text. Serialize the named presentation fields, public-state
flag, existing unit-test examples, and seven authored translations as sorted JSON.
For Pedro v5, extract the server and UI JavaScript and UI instructions as plain
text. Serialize the named presentation fields, unit tests, and seven authored
translations as sorted JSON. For v6, extract the server JavaScript and serialize
only the unit tests.
For Court Piece v5, extract the server and UI JavaScript and UI instructions
as plain text. Serialize the named presentation fields, existing unit-test
examples, and seven authored translations as sorted JSON. For v6, extract
only the UI JavaScript.
For Machi Koro v8, start with the published v8 authoring package. Extract
the server and UI JavaScript, rules and UI instructions as plain text.
Serialize the named presentation fields, unit tests and seven authored
translations as sorted JSON. The repair publishes as v9. The
[original rulebook](https://www.buffalolib.org/sites/default/files/gaming-unplugged/inst/Machi%20Koro%20Instructions.pdf)
specifies separate starting cards, reverse-order restaurant payments, and
one copy of each major establishment per city. This version uses a fixed
market with Stadium as its sole major establishment and a 120-turn cap.
For Texas 42 v5, extract the server and UI JavaScript, description, rules, and
UI instructions as plain text. Serialize the named presentation fields, unit
tests, and seven authored translations as sorted JSON.
For Love Letter v6, extract the server and UI JavaScript, rules and UI
instructions as plain text. Serialize the named presentation fields, existing
unit-test examples and seven authored translations as sorted JSON.
For King of New York v4, extract the server and UI JavaScript, rules and UI
instructions as plain text. Serialize boards, piece types, strings, viewport,
unit tests and the seven authored translations as sorted JSON.
For Spirit Island: Branch & Claw, export the v2 server and UI JavaScript and
plain-text UI instructions. Serialize boards, piece types, strings, viewport,
unit-test examples and the seven authored translations as sorted JSON. This
repair publishes as v3. The BuildPlay variant uses nine lands, shared powers
and a fixed Blight limit. The [base rulebook](https://shop.greaterthangames.com/products/spirit-island)
and [expansion rulebook](https://shop.greaterthangames.com/products/spirit-island-branch-claw)
provide the reference for Ravage, Build, Explore and the defeat timing.
For Shut the Box v8, export the pinned server and UI JavaScript, rules and UI
instructions as plain text. Serialize the boards, piece types, viewport, strings,
public-state flag, existing unit-test examples and seven authored translations
as sorted JSON. The repair publishes as v9. BuildPlay gives each player one
turn, allows one die after 7, 8 and 9 are shut, and treats equal low scores as
a draw, including zeros. [Masters Traditional Games](https://www.mastersofgames.com/rules/shut-box-rules.htm)
and [Flexcut](https://www.flexcut.com/assets/Shut-the-box-rules.pdf) describe the
roll, tile selection and scoring rules.
For Shut the Box v9, extract only the UI JavaScript. The v10 repair makes
display pieces explicitly passive in the board host.

For Sungka v7, export the pinned server and UI JavaScript and plain-text UI
instructions. Serialize the named presentation fields, public-state flag,
existing unit-test examples and seven authored translations as sorted JSON.
The repair publishes as v8. The [Cheshire East Filipino Community edition](https://cheshireeastfilipinocommunity.org.uk/games/games/sungka.html)
documents single-round play, and [de Voogt's Philippine Sungka study](https://asianethnology.org/article/149599-philippine-sungka-and-cultural-contact-in-southeast-asia/attachment/313510.pdf#page=4)
documents relay sowing and capture across the board. BuildPlay keeps the
sequential opening, the opposite-house capture condition and the 300-move limit.

For Zendo v5, extract the server and UI JavaScript and plain-text UI
instructions from the pinned authoring package. Serialize the named
presentation fields, existing unit-test examples and seven authored
translations as sorted, two-space-indented UTF-8 JSON. The repair publishes
as v6. [Looney Labs’ rules](https://www.looneylabs.com/content/zendo) provide
the reference for the opposing opening examples, public marks and victory
by deduction. BuildPlay uses a server moderator, 16 fixed hypotheses,
elimination on a wrong guess and a 30-build limit.

For Elder Sign v7, export the pinned server and UI JavaScript and plain-text UI
instructions. Serialize boards, piece types, strings, viewport, the existing
unit-test examples and the seven authored translations as sorted JSON. The
repair publishes as v8. The BuildPlay variant uses original rooms, two to four
investigators and a shared goal of eight signs before ten doom or 30 attempts.
Fantasy Flight Games documents assigning dice, rerolling and adventure failure
in the [revised rulebook](https://www.fantasyflightgames.com/ffg_content/Elder%20Sign/support/SL05_ES_Revised_Rulebook.pdf).
Use the same export for v9. The v10 repair brings the v8 board and rules
improvements to the v9 package with its custom dice artwork and localized
room rewards and penalties.

For Joking Hazard v5, export the pinned server and UI JavaScript and plain-text
UI instructions. Serialize the viewport, boards, piece types, strings, and
seven authored translations as sorted JSON. The patch preserves BuildPlay's
three- or four-player original text-panel edition with five-card hands, a
prewritten two-panel setup, a rotating judge and a five-point goal. Compare
[Explosm's round rules](https://rules.dized.com/game/-fNFrVjSTYayA5YRw9ua3g/2LqaKZIdTiGitP4xd1b9mA/playing-a-round)
and [FAQ](https://rules.dized.com/game/-fNFrVjSTYayA5YRw9ua3g/faq).

For What Do You Meme? v4, extract the server and UI JavaScript and plain-text
UI instructions. Serialize the named presentation fields, approved examples
and schemas, and seven authored translations as sorted JSON. Omit the
presentation's assets and motion fields when the patched values are `null`.
The repair publishes as v5. BuildPlay uses original text scenes and captions,
three or four seats, five-card hands and a five-point goal. The
[Relatable rules](https://relatable.com/products/what-do-you-meme-core-game)
and [core instruction sheet](https://www.gameon.cafe/Pdf/GameInstructions/What%20do%20You%20Meme_EN.pdf)
describe anonymous caption submission, judge rotation and round scoring.
For v5, extract `server.js` and the sorted `unit_tests.json` from the pinned
authoring package. This follow-up publishes as v6 and enforces the existing
submission order in the rules.

For Mia v7, export the pinned server and UI JavaScript, rules and UI
instructions as plain text. Serialize the assets, boards, piece types,
strings, viewport, existing unit-test examples, and seven authored
translations as sorted JSON. This repair publishes as v8. BuildPlay uses
six lives, strictly increasing claims after a fresh roll, and a restart by
the player who lost a life if they remain in play. An announced Mia can be
doubted or conceded. [Nordic Dice Games](https://nordicdicegames.com/games/mia)
documents the challenge and concede rules, and
[SOL-EXPERT's eMäxchen manual](https://www.sol-expert-group.de/media/content/Produktanleitungen/76400_eM%C3%A4xchen_DINlang_EN%281%29.pdf#page=11)
documents the roll ranking.

For Funemployed v4, export the server and UI JavaScript and plain-text UI
instructions. Serialize the viewport, boards, piece types, strings, assets,
motion, existing unit-test examples and schemas, and seven authored translations
as sorted JSON. Omit assets and motion when their patched values are `null`.
The v5 repair keeps BuildPlay's three- or four-player variant with original
job questions, one private qualification pitch per applicant, a rotating
interviewer, and a five-point goal. The interviewer now receives a shuffled
slate and unfinished pitches stay private on forfeit.
[Mattel's instruction sheet](https://service.mattel.com/instruction_sheets/FFV29-Eng.pdf)
documents the tabletop résumé-building and live interview rules.

For Rumis v6, extract the pinned server and UI JavaScript and plain-text UI
instructions. Serialize the named presentation fields, public-state flag,
tutorial and seven authored translations as sorted, two-space-indented UTF-8
JSON. The repair publishes as v7. BuildPlay uses a fixed stepped 6×6 tower for
two to four players, gap-free stacks, and automatic turn skips. Compare
[Murmel's fourth-edition rulebook](https://www.bambusspieleverlag.de/archiv/spiele/z_murmel/download/rumis_spielanleitung_e.pdf)
for face contact and scoring.

Normalize each source file to
one final newline before applying the corresponding diff with
`git apply --unidiff-zero`. Put the amended fields back into the package and
follow the [game update workflow](../../GAME_DEVELOPMENT_GUIDE.md).

The [browser audit manifest](chaos-audit.json) pins the five browser repairs to
their catalog versions. [The repair workflow](../../.github/workflows/game-repairs.yml)
builds those candidates, runs the randomized desktop and touch checks, and
generates publication playthroughs. Its [candidate script](../../audit/game-repair.py)
also inserts Boggle's current rules dictionary and translations.
| Catch the Ten | 5 | `4c198ba6-8c6e-4950-b670-59fe235e33b9` |

For Go Fish (Alternate Edition) v5, sort JSON object keys, omit synthesized
English from the authored translations, and extract the rules and UI
instructions as plain text.

| Name That Tune | 4 | `bfb9889e-d45a-41d1-933a-cf805f8bf074` |

For Name That Tune v4, extract the pinned server and UI JavaScript, rules and UI
instructions as plain text. Serialize the presentation's assets, boards, motion,
piece types, strings and viewport, plus the tutorial, approved examples and
schemas, and seven authored translations as sorted JSON. The patch represents
the removed assets and motion fields as `null`. It keeps BuildPlay's text
clues, ordered written notes and four-choice bidding format, adapted from
the Bid-a-Note round. [FOX format](https://www.foxflash.com/shows/name-that-tune/info/) ·
[Hasbro rules](https://www.hasbro.com/common/instruct/NAMETHAT.PDF)

For The Crew v5, extract the pinned server and UI JavaScript and UI instructions
as plain text. Serialize the boards, piece types, strings and viewport, the
existing approved examples and their schemas, and the seven authored
translations as sorted JSON. The patch publishes as v6 and keeps the
three- or four-player mission with four auto-assigned tasks, the first seat
leading, and radio signals limited to the trick leader.
[Thames & Kosmos manual](https://cdn.shopify.com/s/files/1/0104/6331/3977/files/691868_Crew_Manual.pdf?v=1780593954)

For Trivial Pursuit v4 (`ae0fe2d3-95c1-4a52-be83-5b6100cb091f`), extract
the pinned server and UI JavaScript and UI instructions as plain text.
Serialize the boards, piece types, strings, viewport, existing approved
examples and schemas, and the seven authored translations as sorted JSON.
The patch publishes as v5. BuildPlay uses a 24-space loop for two to four
players, wedge awards for headquarters and every second correct answer in a
streak, and a final question after earning all six wedges.
[Hasbro’s Classic Edition rules](https://instructions.hasbro.com/en-au/instruction/trivial-pursuit-game-classic-edition)
document the category and wedge goal.

For Matador v6, export the pinned server and UI JavaScript and plain-text UI
instructions. Serialize the boards, piece types, strings, viewport, existing
approved examples and schemas, and seven authored translations as sorted JSON.
The repair publishes as v7. It keeps the two- to four-seat, single-hand draw
variant with five tiles each, a free opening play by the highest-double holder
(or highest tile holder), and lowest-pip scoring when blocked. The
[Cardinal instructions](https://s3.amazonaws.com/cardinalcdn/instructions/T98405_0096_20096632_NBL_IS_R1_CGI_Dom_Dbl9_Color_Dot_Dom_Blk_Gld_Tin_OL.pdf)
document the sum-of-seven rule, four wild tiles and in-line doubles.
[Pagat](https://www.pagat.com/domino/line/matador.html) documents wild-tile
orientation, blocked-hand scoring and deal and draw variants.

For Trivial Pursuit v5, extract the pinned UI JavaScript and sorted piece
types. The follow-up publishes as v6 and fits Arabic scene labels to the
renderer’s fixed text origin while keeping adjacent position markers apart.

For The Quacks of Quedlinburg v2 (`a37d8e53-5d67-457e-9f6b-3681ff4b6e47`),
extract `server.js`, `ui.js`, and `ui_instructions.txt` as text. Serialize the
boards, piece types, strings, viewport, approved examples and schemas
(`unit_tests.json`), and seven authored translations as sorted, indented UTF-8
JSON. Apply `the-quacks-of-quedlinburg-v2.patch` to build v3. BuildPlay uses
nine rounds of alternating draws, banks the potion sum as points and coins,
allows one purchase per round, and forfeits both points and shopping when
the white chips exceed seven. The repair keeps those rules and records the
last action across turn and round changes, rejects malformed move fields,
and reports wins and ties to the Portal.
[Schmidt Spiele English rulebook](https://www.schmidtspiele.de/files/Retail/72dpi_PNG/88220_Quack_rules_english_2024.pdf)

For Pig (100 points) v4, export the pinned `server.js`, `ui.js`, and
`ui_instructions.txt` as text. Serialize the boards, piece types, strings,
viewport, approved examples and schemas (`unit_tests.json`), and seven
authored translations as sorted, two-space UTF-8 JSON. Apply
`pig-100-v4.patch`. The game uses one die with two to four players in join
order. A 1 loses the turn total, and the first player to bank at least 100
wins. Holding at zero passes, and a departure awards the match to the
highest-scoring remaining player, with join order breaking ties.
[Neller and Presser’s rules](https://cupola.gettysburg.edu/csfac/7/)

For Las Vegas v7 (`3755c93c-2997-4157-a662-936bdde2b517`), extract the
pinned server and UI JavaScript, rules and UI instructions as plain text.
Serialize the named presentation fields, approved examples and schemas, and
seven authored translations as sorted JSON. The repair publishes as v8.
BuildPlay uses four rounds for two to four seats, eight dice per seat, an
unlimited bank and a draw on equal final cash. The
[Ravensburger/alea rulebook](https://www.ravensburger.org/spielanleitungen/ecm/Spielanleitungen/26938_Vegas_EN.pdf)
documents choosing all dice of one face and dropping all tied counts before
awarding bills.

For Monopoly City v6, export the pinned server and UI JavaScript, rules and UI
instructions as plain text. Serialize boards, piece types, strings, viewport,
the approved examples and schemas (`unit_tests.json`), and the seven authored
translations as sorted, two-space-indented UTF-8 JSON. Apply
`monopoly-city-v6.patch` to build v7. BuildPlay uses a 16-space loop with
direct purchases, one rent-doubling tower per district, and a 20-round
net-worth finish. The patch numbers pawns and ownership, keeps roll and
purchase feedback on the board, and reports whether the free-tower draw
placed a tower. [Hasbro's rulebook](https://instructions.hasbro.com/en-us/instruction/monopoly-city)
documents the tabletop edition's districts, development, Chance and rent.

For Jungle v8, export `server.js`, `ui.js` and `ui_instructions.txt` as text.
Serialize boards, viewport, piece types, strings, the approved examples and
schemas (`unit_tests.json`), and the seven authored translations as sorted,
two-space-indented UTF-8 JSON. Apply `jungle-v8.patch` to build v9.
The layout gives the board more space, marks legal sources and destinations,
and records the last move, capture and ending reason. A rat in an enemy trap
loses its special attack against an elephant. The variant keeps Wolf above
Dog, reciprocal Rat–Elephant captures on land, loss when blocked, and a
240-ply draw limit. [Yellow Mountain Imports](https://www.ymimports.com/pages/how-to-play-jungle)
describes the board and terrain. [Leiden University](https://liacs.leidenuniv.nl/~visjk/doushouqi/about.html)
documents variation in ranks and capture rules.

For Call Bridge v7, export the pinned server and UI JavaScript and plain-text
UI instructions. Serialize boards, piece types, strings, viewport, the approved
examples and schemas (`unit_tests.json`), and the seven authored translations as
sorted, two-space-indented UTF-8 JSON. Apply `call-bridge-v7.patch` to build v8.
BuildPlay uses four individual seats, one deal, bids from 2 to 8 and integer
scoring with an overtrick bonus. The board fits two rows of cards, shows bids,
tricks and final points, and keeps the most recently completed trick public.
[Pagat's contributor rules](https://www.pagat.com/auctionwhist/call_bridge.html)
document following suit, compulsory winning trump and the overtrick variant.

For Junqi v7, export `server.js`, `ui.js` and `ui_instructions.txt` as text.
Serialize the boards, piece types, strings, viewport, approved examples and
schemas (`unit_tests.json`), and seven authored translations as sorted,
indented UTF-8 JSON. Apply `junqi-v7.patch` to build v8. BuildPlay uses
two-player hidden deployment, persistent battle reveals, orthogonal roads
and a 400-ply strength finish. The repair draws the existing road and rail
network, identifies legal actions, reports battles and endings, keeps covered
ranks from computer move scoring, and ends the match when a bomb takes a flag.
[Yellow Mountain Imports](https://www.ymimports.com/pages/how-to-play-luzhanqi)
documents the setup, movement and camp conventions.
[Fog of Chinese Chess](https://fogofchinesechess.com/rule?game=luzhanqi&lang=en)
documents the hidden-mode mine and flag interactions, including bomb captures.

For Hearts v5, export the pinned authoring package. Extract `server.js`,
`ui.js`, `rules.txt` and `ui_instructions.txt` as text. Serialize the boards,
motion, piece types, strings, viewport, tutorial, approved examples and schemas
(`unit_tests.json`), and seven authored translations as sorted, two-space UTF-8
JSON. Apply `hearts-v5.patch` to build v6. BuildPlay plays one 13-trick hand with
four players and no passing. The repair preserves the completed trick and its
penalties on the table, explains legal play, and reports tied low scores as a
draw to the Portal.
[Bicycle Cards rules](https://bicyclecards.com/how-to-play/hearts)
[Pagat rules and variants](https://www.pagat.com/reverse/hearts.html)


For Whist v7, export the pinned server and UI JavaScript and plain-text UI
instructions. Serialize the assets, boards, piece types, strings, viewport,
approved examples and schemas (`unit_tests.json`), and seven authored
translations as sorted, two-space-indented UTF-8 JSON. Apply
`whist-v7.patch` to build v8. Remove the optional assets field when its
patched value is `null`. BuildPlay plays one thirteen-trick hand with
opposite-seat partners and a majority-of-tricks finish. The repair shows
the turned trump in the opening trick, highlights legal cards, and reports
each completed trick and the final partnership totals.
[Bicycle Cards](https://bicyclecards.com/how-to-play/whist) and
[Pagat](https://www.pagat.com/whist/whist.html) document the deal and trick play.

For Makruk v8, export the pinned server and UI JavaScript, rules and UI
instructions as plain text. Serialize boards, motion, piece types, strings,
viewport, approved examples and schemas, and seven authored translations as
sorted, two-space-indented UTF-8 JSON. Apply `makruk-v8.patch` to build v9.
BuildPlay keeps the automatic endgame counts, sixth-rank promotion, and
240-ply draw limit. The repair fits the board to narrow screens, marks move
destinations and the checked king, records the last move and result, and
draws immediately when only the kings remain.
[Thai Makruk Association competition laws](https://thaisports.org/wp-content/uploads/2026/10/%E0%B8%81%E0%B8%95%E0%B8%B4%E0%B8%81%E0%B8%B2%E0%B8%AB%E0%B8%A1%E0%B8%B2%E0%B8%81%E0%B8%A3%E0%B8%B8%E0%B8%81%E0%B9%84%E0%B8%97%E0%B8%A2_2569-final_A1.pdf)
and [PyChess's Makruk rules](https://www.pychess.org/variants/makruk)
document piece movement, promotion, and endgame counting.

For Connect6 v7, export the pinned authoring package. Extract `server.js`,
`ui.js`, `description.txt`, `rules.txt`, and `ui_instructions.txt` as
plain text. Serialize assets, boards, piece types, strings, viewport, tutorial,
approved examples and schemas (`unit_tests.json`), and the seven authored
translations as sorted, two-space UTF-8 JSON. Apply `connect6-v7.patch`.
BuildPlay uses a 19×19 board with a one-stone Black opening and two stones per
turn thereafter. The first placement that makes a line of six or more wins,
and a full board without a line is a draw. The repair shows legal
intersections and winning stones, and uses recent Portal board snapshots to
mark the latest placement during play.
[Wu and Huang’s original rules](https://citeseerx.ist.psu.edu/document?doi=e9b19cada3d7391a19727abffb6d04a6c77c4376&repid=rep1&type=pdf)

For Big Two v5 (`85b02c4a-0bfa-4190-92c2-4a93865d43b7`), export the pinned
`server.js`, `ui.js`, and `ui_instructions.txt` as text. Serialize boards,
viewport, piece types, strings and the seven authored translations as sorted,
two-space-indented UTF-8 JSON. Apply `big-two-v5.patch` to build v6. The repair
shuffles each hand using the match seed, highlights cards that can complete
a legal play, and shows turn, pass and winner feedback. BuildPlay uses one
13-card hand for each of four seats, the 3♦ opener, suit order ♦–♣–♥–♠,
low twos in straights, a new lead after three passes, and an immediate win
for the first empty hand.
[Pagat's Big Two rules](https://www.pagat.com/climbing/bigtwo.html)
[playte's Big Two rulebook](https://gamers-hq.de/media/pdf/c2/03/7c/Big2_rule_v2-EN.pdf)

For Big Two v6, export the same files and apply `big-two-v6.patch` to build v7.
The follow-up makes seat panels and table cards explicitly read-only,
separates neighboring card outlines, and reduces the work of finding legal
combinations on each interaction. The combination order stays the same.

For Spades v3, export the pinned authoring package. Extract `server.js`,
`ui.js`, `rules.txt`, and `ui_instructions.txt` as plain text. Serialize the
boards, piece types, strings, viewport, approved examples and schemas
(`unit_tests.json`), and the seven authored translations as sorted, two-space
UTF-8 JSON. Apply `spades-v3.patch` to build v4. BuildPlay uses one 13-trick
deal with four individual seats, free suit choice, and manual trick
collection. The repair highlights playable cards, keeps the completed trick
and its winner visible, shows the final result, and limits redeal and AI
mode changes to the acting seat in free games.
[Bicycle Cards](https://bicyclecards.com/how-to-play/spades/) and
[Pagat](https://www.pagat.com/auctionwhist/spades.html) document trump and
trick ranking and describe conventional bidding and suit restrictions.

For Chu Shogi v6, export the pinned authoring package. Extract `server.js`,
`ui.js`, `rules.txt`, and `ui_instructions.txt` as plain text. Serialize
boards, piece types, strings, viewport, approved examples and schemas
(`unit_tests.json`), and the seven authored translations as sorted,
two-space UTF-8 JSON. Apply `chu-shogi-v6.patch` to build v7.
The repair marks legal actions on a larger board, confirms Lion routes and
promotion choices, and displays the last move and result. It fixes Lion jumps,
defended Lion captures, repeat promotions, and replies to a pending bare-royal
claim. BuildPlay uses capture of the last royal, a one-reply bare-royal rule,
promotion in place on the last rank for stranded pawns and lances, the classic
counterstrike restriction, and a 200-ply draw.
[Japanese Chu Shogi Federation competition rules](https://www.chushogi-renmei.com/kouza/rule2007.htm)
· [Lishogi Chu Shogi rules](https://lishogi.org/variant/chushogi)

For Chu Shogi v7, extract the pinned `ui.js` and apply `chu-shogi-v7.patch` to
build v8. The markers are decorative and the selected piece exposes its
selection state to the Portal.

For Cee-lo v9, export the pinned server and UI JavaScript as plain text.
Serialize the boards, piece types, strings, viewport, approved examples and
schemas, seven authored translations, and `all_state_public` as sorted,
two-space UTF-8 JSON. Apply `cee-lo-v9.patch` to build v10. The table keeps
each player's dice and rank from the previous round until they roll again.
It reports who scores or ties, highlights the active player, and publishes
the match winner even in a free game. Public dice and scores allow continuous
pass-and-play. BuildPlay keeps its 2–4 seat roll-off, triples above 4–5–6,
scoreless ties, rotating opener and first-to-three finish.
[Netexl’s non-banking rules](https://www.netexl.com/howtoplay/cee-lo/) and
[Nordic Dice Games’ variants](https://nordicdicegames.com/games/cee-lo)
document the shared roll-off structure and common ranking and tie variants.

For Kismet v8, export the pinned authoring package. Extract `server.js`,
`ui.js` and `ui_instructions.txt` as text. Serialize assets, boards, piece
types, strings, viewport, approved examples and schemas (`unit_tests.json`),
the seven authored translations, and `all_state_public` as sorted, two-space
UTF-8 JSON. Apply `kismet-v8.patch` to build v9. The shared scorecard shows
the acting seat, all scores and bonuses, available points or scratches beside
each category, and the latest scored entry. Tap dice to hold them and reroll
only the free dice. Free matches report a winner or draw.
[Endless Games' printed rules](https://games.hibish.com/kismet/kismet.pdf)
document the colored dice, scoring sections and repeat-Kismet penalty.
BuildPlay keeps first-seat starts, 2–4 seats, optional scratches, and the
published scoring and repeat-Kismet conventions.

For Generala v8, export the pinned authoring package. Extract `server.js`,
`ui.js` and `ui_instructions.txt` as plain text. Serialize assets, boards,
piece types, strings, viewport, approved examples and schemas
(`unit_tests.json`), the seven authored translations, and
`all_state_public` as sorted, two-space UTF-8 JSON. Apply
`generala-v8.patch` to build v9.
The scorecard aligns score and scratch buttons with their categories, marks
the acting seat, and keeps the last score visible. Reroll submits dice holds
with the roll and requires at least one free die. The rules report winners
and draws in free matches, and the public scorecard stays visible in
pass-and-play. BuildPlay keeps eleven categories, the two non-wrapping
straights, first-roll bonuses, and the immediate win for a first-roll
Generala while its row is open. Doble Generala requires a scored Generala,
and five equal dice also qualify for Poker under BuildPlay's rules.
[Bentejuego's rulebook](https://bentejuego.com/wp-content/uploads/2019/01/Instrucciones-generala-bentejuego.pdf)
and [Portal Juegos' Generala manual](https://portaljuegos.wdfiles.com/local--files/generala/Generala-Manual.pdf)
document the shared rules and different scoring conventions.

For Drop Dead v6, export the pinned server and UI JavaScript as plain text.
Serialize boards, piece types, strings, viewport, approved examples and schemas
(`unit_tests.json`), seven authored translations, and `all_state_public` as
sorted, two-space UTF-8 JSON. Apply `drop-dead-v6.patch` to build v7. The table
retains the last roll across turns, marks dice removed by a 2 or 5, and shows
turns, scores and the next roll in a compact layout. Public dice and scores
allow continuous pass-and-play. BuildPlay keeps its 2–4 seat, three-turn
variant with draws for tied leaders. The core rules follow
[Tactic’s dice rules](https://www.tactic.net/site/rules/UK/02480.pdf#page=7)
and [Nice Dice](https://static1.squarespace.com/static/5f3fc1396908093397ea5bbb/t/5f649b5eab0bc632f08b1aee/1600428894278/nice-dice-english-4-drop-dead.pdf).

For Pachisi v6 (`88763d72-3f53-4788-835e-89d6a64f8c59`), export `server.js`,
`ui.js`, and `ui_instructions.txt` from the pinned authoring package.
Serialize assets, boards, piece types, strings, viewport, approved examples and
schemas, the seven authored translations, and `all_state_public` as sorted,
two-space UTF-8 JSON. Apply `pachisi-v6.patch` to build v7.
BuildPlay uses 2–4 individual seats, automatic six-cowrie throws, grace-only
entry, protected castles, capture bonuses, bounce-back on overshoot, and a
150-move safeguard. The repair preserves the bonus when a player passes on
a grace, applies the safeguard on move 150, and reports the winner in free
matches. The compact pawn table shows each pawn's location, legal choices,
the selected destination, captures, passes, and the reason play ended.
[Masters Traditional Games](https://www.mastersofgames.com/rules/pachisi-rules.htm)
and [Islington Education Library Service](https://www.objectlessons.org/wp-content/uploads/2026/10/How_to_play_Pachisi.pdf#page=2)
document the cowrie counts, castles, and capture rules.


For Yut Nori v8, export the pinned authoring package. Extract
`server.js`, `ui.js`, `rules.txt` and `ui_instructions.txt` as plain text.
Serialize assets, boards, piece types, viewport, strings, approved examples
and schemas, the seven authored translations, and `all_state_public` as
sorted, two-space UTF-8 JSON. Apply `yut-nori-v8.patch` to build v9.
The shared 29-station board shows both shortcuts, legal destinations,
automatic throws, stacked and captured mals, and each seat's finish count.
Public state lets local players share the board across turns. The repair
accepts long bonus-throw chains, reports forfeit winners, and ends the match
on the documented 170th move if the race is still open.
BuildPlay uses four mals per seat in 2–4 player singles. It allows a route
choice at the shortcut corners and at Centre, and a mal must move past
Start to finish.
[National Folk Museum of Korea](https://folkency.nfm.go.kr/en/topic/detail/1595)
· [Funsoft's Yut Nori rules](https://funsoft.co.kr/global/yut/)

/^>>>>>>> 772bbcd /d
For Ship, Captain, and Crew v7, export the pinned server and UI JavaScript
and UI instructions as plain text. Serialize the boards, piece types, strings,
viewport, assets, approved examples and schemas (`unit_tests.json`), seven
authored translations and `all_state_public` as sorted, two-space UTF-8 JSON.
Apply `ship-captain-and-crew-4e02-v7.patch` to build v8. The compact board
shows the current player, secured dice, cargo options and the previous turn.
Banking requires a complete 6–5–4, and rerolling replaces both cargo dice.
[Bicycle's rules](https://bicyclecards.com/how-to-play/ship-captain-and-crew)
cover the core turn. BuildPlay plays five rounds with 2–4 players and draws
when leaders tie.

For Bao v6 (`9570c7f2-816b-4d34-b89e-f9f37553da16`), export the pinned
authoring package. Extract `server.js`, `ui.js`, `rules.txt` and
`ui_instructions.txt` as plain text. Serialize assets, boards, piece types,
strings, viewport, catalog examples and schemas (`unit_tests.json`), tutorial,
and the seven authored translations as sorted, two-space UTF-8 JSON. Apply
`bao-v6.patch` to build v7.

The repair aligns captures with the opposite inner pit and requires a
previously occupied landing pit. Captured seeds enter from an inner end and
sow inward. A long non-capturing sow follows the same compulsory-capture and
inner-row rules as any other sow. The compact board highlights legal starts,
previews the first drop, keeps the preceding move and capture count visible,
and explains how the match ended. BuildPlay keeps Bao la kujifunza with two
seeds per pit, automatic capture entry, end-of-turn row checks and a 400-turn
draw limit.
[Limiting Factor's Bao variants](https://limitingfactor.studio/games/bao/) ·
[Donkers, Zanzibar Bao Rules for the Computer](https://cris.maastrichtuniversity.nl/ws/files/1739207/guid-4821b406-227f-42fd-8287-b23510b2c561-ASSET1.0.pdf#page=176)

For Uckers v7 (`356fb234-ea98-4051-a8b4-cac28b91f8af`), export `server.js`,
`ui.js`, `rules.txt`, and `ui_instructions.txt` from the pinned authoring
package. Serialize assets, boards, motion, piece types, strings, viewport,
approved examples and schemas, the seven authored translations, and
`all_state_public` as sorted, two-space UTF-8 JSON. Apply `uckers-v7.patch` to
build v8. The shared cross board shows the clockwise ring, safe doorsteps,
stacked bits, and each private home lane. The repair preserves individual
2–4 seat play and automatic rolls, blocks base entry through an opposing
blob, preserves an earned extra roll when a die cannot be used, and reports
the outcome on home, move-limit and forfeit finishes. The safeguard applies
on the 150th accepted move.
[Uckers.com rules](https://uckers.com/pages/the-rules-of-uckers) ·
[Royal Naval Association](https://www.royal-naval-association.co.uk/get-on-board-these-world-championships)

For Zombie Dice v8 (`1da3b140-022d-43d5-961f-3e44fd8dcd41`), export
the pinned authoring package. Extract `server.js`, `ui.js`, `rules.txt`,
and `ui_instructions.txt` as plain text. Serialize assets, boards, piece
types, strings, viewport, approved examples and schemas (`unit_tests.json`),
the seven authored translations, and `all_state_public` as sorted, two-space
UTF-8 JSON. Apply `zombie-dice-v8.patch` to build v9. The compact table
marks footprint dice, shows the active seat and bankable score, and keeps
the last roll and its bank or bust result visible through the handoff.
Public information stays on the table in pass-and-play. The rules report
the winner in free matches and clarify how the round ends at 13.
BuildPlay keeps 2–4 seats, a fixed first seat, refills when a draw falls
short, and lets tied leaders play full tiebreak rounds.
[Steve Jackson Games rules](https://www.sjgames.com/dice/zombiedice/img/ZDRules_English.pdf)

For Parcheesi v8, export the pinned authoring package. Extract `server.js`,
`ui.js`, `rules.txt`, and `ui_instructions.txt` as plain text. Serialize the
declarative assets, boards, piece types, strings and viewport, along with
`all_state_public`, the tutorial, seven authored translations, and the approved
examples and schemas (`unit_tests.json`) as sorted, two-space UTF-8 JSON.
Apply `parcheesi-v8.patch` to build v9.

The shared board shows the active player, available dice and bonuses, legal
destinations, and the previous move. The rules enforce safety squares and
blockades, allow entry to the home lane only at its turnoff, count
only die values toward a doubles reroll, end unfinished races on move 170,
and report forfeit winners. The BuildPlay variant has 2–4 players with
four pawns each, automatic rolls, optional laps, and the progress safeguard.
[Winning Moves Royal Edition rules](https://winning-moves.com/images/Parcheesi_Rules_2023.pdf)
· [Hasbro rules](https://www.hasbro.com/common/documents/d994fb416bf710149832da38f6b0f2b2/1AA889AD5056900B10304E7F82B7EEAE.pdf)

For Backgammon v13 (`5f5293c3-2a3a-4eec-b631-9debf59be0ca`), export the
pinned authoring package. Extract `server.js` and `ui.js` as plain text and
serialize `piece_types.json`, `strings.json`, `translations.json` (seven
authored locales), and `unit_tests.json` as sorted, two-space UTF-8 JSON.
Apply `backgammon-v13.patch` to build v14.

The board names the active seat, offers a labeled roll button throughout
play, explains bar entry and blocked rolls, and highlights the winner. Help
closes when the viewer loses the turn. The rules report a winner in free
matches. Play remains a single game without a doubling cube, using one
opening die per seat and allowing undo within an unfinished turn.
[U.S. Backgammon Federation rules](https://usbgf.org/backgammon-basics-how-to-play/)

For Nim v8, extract `server.js` and `ui.js` as text from the pinned
authoring package. Serialize the declarative assets, boards, piece types,
strings and viewport, the seven authored translations, and the approved
examples and schemas (`unit_tests.json`) as sorted, two-space UTF-8 JSON.
Apply `nim-v8.patch` to build v9. The compact board marks legal piles and
shows only the selected pile's legal amounts. The next seat can see the last
removal and which stones it took. The final board names the winner and
retains the last removal. BuildPlay uses two players and fixed piles of
3, 5 and 7, with the last stone winning.
[Bouton's original rules](https://webdocs.cs.ualberta.ca/~hayward/cgt/asn/bouton1901.pdf#page=2)

For Senet v8 (`5292ce7b-b39c-4a1c-a652-473a1e5a5881`), export the
pinned authoring package. Extract `server.js`, `ui.js`, and
`ui_instructions.txt` as plain text. Serialize the boards, motion,
piece types, strings, viewport, approved examples and schemas
(`unit_tests.json`), and seven authored translations as sorted,
two-space UTF-8 JSON. Apply `senet-v8.patch` to build v9.

Both seats use the same 30-house board. Select a highlighted pawn
to see its destination, and tap or drag to play. The board marks the
special houses, shows both bear-off counts, and replays moves, water
returns and captures. The rules protect pieces in houses 28 and 29,
enforce enemy blockades on retreats and exact exits, and finish an
unfinished race on move 150. Free matches and forfeits report the winner.
BuildPlay retains five alternating pawns per side, automatic casts,
capture to the first empty house below the hit, and the house 30 exit
exception when houses 1–10 are empty.
[Milwaukee Public Museum rules](https://www.mpm.edu/sites/default/files/images/content/education/programs/curiosity/may/senet_v3.pdf)
· [Moddable Games rules](https://rules.moddable.games/senet/)

For Dos v9 (`1273748c-c263-4080-bd5b-8a26c5390494`), export the pinned
authoring package. Extract `server.js`, `ui.js`, and `ui_instructions.txt`
as plain text. Serialize the declarative strings, approved examples and
schemas (`unit_tests.json`), and seven authored translations as sorted,
two-space UTF-8 JSON. Apply `dos-v9.patch` to build v10.

BuildPlay uses the original center-row matching rules for a two-player,
single-hand game. The repair uses seeded shuffles, highlights legal cards
and targets, protects staged bonus cards, and shows the previous action,
forced draws, and winner. [Mattel's original DOS rules](https://service.mattel.com/instruction_sheets/FRM36-Eng.pdf)

For Beat the Landlord v5 (`096152e8-296d-49cc-b662-23a006f7c2ce`), export the
pinned version and split it into `server.js`, `ui.js` (the package's
`ui_code`), `rules.txt`, `ui_instructions.txt`, and the JSON files named in
`beat-the-landlord-v5.patch`. Use sorted keys, two-space indentation and a
final newline. Apply the patch with `patch -p1` and put each file back in its
original field. The repair hides the reserve during bidding, makes play
confirmation explicit, and shows actionable controls, passes, and the team
result on a two-row card table. Single-card plane wings must be outside the
core ranks. The existing one-round auction, all-pass fallback and match-pot
scoring follow BuildPlay's three-player variant.

For Dara v7 (`a3d6d097-216d-4c8e-aa8c-16cc3d8c2d10`), export the
pinned authoring package. Extract `server.js`, `ui.js`, and
`ui_instructions.txt` as plain text. Serialize the boards, motion, piece
types, strings, viewport, public-state flag, existing approved examples
and schemas (`unit_tests.json`), and the seven authored translations as
sorted two-space UTF-8 JSON. Apply `dara-v7.patch` to build v8.

Both seats see the same board in pass-and-play. Legal placements commit
on tap, and marked stones can slide by tap or drag. A slide that earns a
capture waits for the choice of opposing stone. The board shows whose
turn it is, available reserves, the last move and capture, and the
reason the match ended. Forfeits report a winner regardless of the token
pot. The rules retain the Niger-style placement ban on threes, protected
enemy lines, and the 40-turn limit without a capture.
[Digital Ludeme Project's Dra](https://ludii.games/details.php?keyword=Dra) ·
[Lemery Games' Dara rulebook](https://c.tabletopia.com/games/ludos-africa/rules/dara-rulebook/en)

For Karuba v6 (`6c7f8716-06ca-42d2-9691-061e81fa14bd`), export the
pinned authoring package. Extract `server.js`, `ui.js`, and
`ui_instructions.txt` as plain text. Serialize the assets, boards, piece
types, strings, viewport, approved examples and schemas (`unit_tests.json`),
and seven authored translations as sorted, two-space UTF-8 JSON. Apply
`karuba-v6.patch` to build v7.

The layout gives the island the full width and shows legal setup pairs,
roads, movement steps, treasure, turn feedback, and final scores. The rules
validate move shapes, prevent a route from returning to its starting tile,
and report terminal outcomes with or without stakes. BuildPlay retains
sequential turns on separate islands, a recreated 36-tile deck, fixed
5/4/3/2 temple scoring with same-round compensation, and draws on tied scores.
[HABA's Karuba rulebook](https://cdn.1j1ju.com/medias/44/3b/7a-karuba-rulebook.pdf)

For Dice Throne v4 (`ae0341d0-c1c5-4c2f-a6f4-a14f7fde0297`), export the
pinned authoring package. Extract `server.js`, `ui.js` (the package's
`ui_code`), `rules.txt`, and `ui_instructions.txt` as plain text. Serialize
`boards`, `piece_types`, `strings`, `viewport`, the existing approved
examples and schemas (`unit_tests.json`), and the seven authored
`translations` as sorted two-space UTF-8 JSON. End each file with a newline
and apply `dice-throne-v4.patch` with `patch -p1`.

BuildPlay's two original heroes keep their 30-HP duel, automatic defense,
card deck and status rules. The compact board shows both heroes' status,
the currently legal abilities, the effects of cards and abilities, and
combat and turn-start results. The server reports wins in free and staked
matches, including forfeits. A queued Lucky Charm must be used before
playing another, and bonus-only attack cards are playable before the
attack window closes. [Publisher rules reference](https://dice-throne.rulepop.com/)

For Shatranj v6 (`69f949b3-80f8-4022-824a-19957dc2cbad`), extract the
pinned authoring package's server and UI JavaScript and UI instructions as
plain text. Serialize its boards, motion, piece types, strings, viewport,
public-state flag, approved examples and schemas, and seven authored
translations as sorted, two-space UTF-8 JSON. End each file with a newline.
Apply `shatranj-v6.patch` with `patch -p1` to build v7.

The board marks legal pieces, captures and the last move, names the player
to move, and explains the result. Pass-and-play uses a shared orientation
and skips the private handoff. The rules reject extra move fields and report
the winner or draw independently of the token pot, including after a
forfeit. BuildPlay uses the two-player e-file setup, automatic ferz
promotion, stalemate wins, one reply to a bared king when a legal move is
available, and a 240-half-move draw limit.
[H. J. R. Murray's A History of Chess](https://upload.wikimedia.org/wikipedia/commons/d/db/A_History_of_Chess_HJR_Murray.pdf#page=90)
· [PyChess rules](https://www.pychess.org/variants/shatranj)

For 4 player chess v5 (`9ec4c247-3a06-4099-a529-7912e53f31fa`), export the
pinned authoring package. Extract `server.js`, `ui.js` (the package's
`ui_code`), and `ui_instructions.txt` as plain text. Serialize the boards,
piece types, strings, viewport, existing approved examples and schemas
(`unit_tests.json`), and seven authored translations as sorted two-space
UTF-8 JSON. End each file with a newline and apply
`four-player-chess-v5.patch` with `patch -p1` to build v6.

The board identifies the active player and the two teams, distinguishes legal
moves from captures, highlights the last move and checked kings, and shows
material, eliminated armies, and the game result. Bounds checks prevent
pawn, knight and king attacks from wrapping between files. BuildPlay
preserves protection of both allied kings, far-edge queen promotion,
elimination when a seat has no legal move, and the 24-turn material result.
[FIDE movement rules](https://handbook.fide.com/chapter/e012023) ·
[Chess.com four-player teams rules](https://support.chess.com/en/articles/8614233-4-player-chess-4pc)

For v7, apply `four-player-chess-v6.patch` to `ui.js` from pinned v6.
It explicitly marks decorative squares as having no actions, so the renderer
only exposes legal pieces and destinations as interactive.

For Chess v9, export the pinned authoring package. Extract `server.js`,
`ui.js`, `rules.txt`, and `ui_instructions.txt` as text with one trailing
newline. Serialize `piece_types.json`, `strings.json`, and the seven authored
`translations.json` entries as sorted, two-space UTF-8 JSON. Apply
`chess-v9.patch` with `patch -p1` to build v10. The board shows the side to
move, algebraic coordinates, the last move, check, and the final result.
Promotion is tied to the selected destination and can be cancelled before
submission. The server enforces the move shape and uses only legal moves
to disambiguate algebraic notation. BuildPlay retains automatic threefold
and 50-move draws and its 240-ply cap.
[FIDE Laws of Chess](https://handbook.fide.com/chapter/E012023)

For Shatar v6 (`a80478f8-b0be-4a4a-96aa-fbb5a3427c4c`), export the pinned
authoring package. Extract `server.js`, `ui.js` (the package's `ui_code`),
and `ui_instructions.txt` as text. Serialize the boards, motion, piece types,
strings, viewport, public-state flag, approved examples and schemas
(`unit_tests.json`), and seven authored translations as sorted two-space
UTF-8 JSON. End each file with a newline and apply `shatar-v6.patch`
with `patch -p1` to build v7.

The public board opens directly in pass-and-play. It shows the active side,
legal moves and captures, checked kings, the last move and the result.
Authoritative rules validate the exact move shape and report wins and draws
for zero-token matches as well as staked matches. BuildPlay's simplified
Shatar allows optional initial d- and e-file pawn double steps, promotes pawns
to bers, and draws after mori mate, stalemate or 160 plies.
[AncientChess rules](https://ancientchess.com/page/play-shatar.htm) ·
[Historical Chess Variants](https://www.chessvariants.org/historic.dir/HistoricalChessVariants.pdf#page=9)

For Quoridor v6 (`9edbc3e1-03d3-4a05-9861-ad64372bd133`), export the
pinned authoring package. Extract `server.js` and `ui.js` from the code fields
and `rules.txt` and `ui_instructions.txt` from the corresponding text fields.
Serialize the UI assets, boards, motion, piece types, strings and viewport,
the existing approved examples and schemas (`unit_tests.json`), and the
seven authored translations as sorted two-space UTF-8 JSON. End each file
with a newline and apply `quoridor-v6.patch` with `patch -p1` to build v7.

The shorter board names the active player, separates pawn and wall targets,
and highlights the latest action. A goal-row win reports the winning seat at
any stake. This is the two-player 9×9 game, with 10 walls per player, edge
sidesteps when the straight jump is blocked, and Player 1 opening consistently.
[Gigamic's rules](https://export.gigamic.com/wp-content/uploads/2021/01/INS-RULES-QUORIDOR_10-2016.pdf#page=2)
· [Board Game Arena's edge-jump reference](https://boardgamearena.com/gamepanel?game=quoridor)

For Zamma v6 (`f23bbd6a-c5f3-4aa7-83e9-aa5c99812aff`), export the pinned
authoring package. Extract `server.js`, `ui.js` (the package's `ui_code`),
`rules.txt`, `ui_instructions.txt`, and `tutorial.html` as text. Serialize
boards, motion, piece types, strings, viewport, unit tests, translations and
the public-state flag as sorted two-space UTF-8 JSON using the field names as
filenames. End each file with a newline and apply `zamma-v6.patch` with
`patch -p1` to build v7.

This public-information board opens directly in pass-and-play. Legal starting
pieces, the remaining jumps in a compulsory capture, and the previous move
are marked on a viewport sized around the 9×9 board. The variant uses the
Mauritanian immediate-removal rule, a free opening, enforced longest
captures, and a draw after 20 consecutive turns without a capture.
[MindSports Zamma rules](https://www.mindsports.nl/index.php/on-the-evolution-of-draughts-variants/draughts-variants/505-zamma) ·
[OuglSoft Dhamet rules](https://ouglsoft.com/en/legal/dhamet/rules/)

For Scopa v5 (`48e5246c-863a-4022-af32-118b45546aa6`), export the pinned
authoring package. Extract `server.js`, `ui.js` (the package's `ui_code`),
and `ui_instructions.txt` as text. Serialize boards, viewport, piece types,
strings, approved examples and schemas (`unit_tests.json`), and the seven
authored translations as sorted two-space UTF-8 JSON. End each file with a
newline and apply `scopa-v5.patch` with `patch -p1` to build v6.

The board names the player to move and highlights legal capture choices,
selected cards, and the last play. A separate action places a selected card
when it cannot capture. The final board itemizes the points and names the
winner or draw. The server reports the outcome independently of the token
pot. BuildPlay retains a single deal for two players with French suits and
traditional four-suit primiera scoring.
[Modiano rules](https://www.modiano.it/en/game/scopa/) ·
[IELLO rulebook](https://iellogames.com/wp-content/uploads/2025/03/Scopa_Rulebook_EN_V06.pdf)

For Lantern Quay v4 (`5ee31421-4059-4a2c-83f8-54deeb5cd5cb`), export the
pinned v3 authoring package. Extract `server.js`, `ui.js` (the package's
`ui_code`) and `ui_instructions.txt` as text. Serialize boards, piece types,
strings, viewport, the approved examples and schemas (`unit_tests.json`),
and the seven authored translations as sorted two-space UTF-8 JSON. Decode the
`bg` and `ring` assets to SVG files and add line breaks between adjacent tags.
End each file with a newline, apply `lantern-quay-v3.patch` with `patch -p1`,
and encode the resulting SVG files as data URIs for their original asset entries.

The board shows legal claims as marked berths and numbered buttons, identifies
the active captain and berth, and shows cash, berth values, action feedback and
the final result. The rules retain the amount of a failed dispatch payment so
the result can show the unpaid bill. Lantern Quay is BuildPlay's 24-space
harbor variant, with one die, mandatory purchases, paired-berth fees, dispatches,
customs passes, and a cash-first result at the first unpaid bill.
[Published Lantern Quay v3](https://buildplay.fun/games/5ee31421-4059-4a2c-83f8-54deeb5cd5cb/versions/3) ·
[Hasbro's Monopoly rules](https://www.hasbro.com/common/documents/dad288661c4311ddbd0b0800200c9a66/8A23D51B5056900B10D5D32DB7705A7D.pdf#page=3)

For Chase the Ace v3 (`bcac053c-a452-49e7-8736-899302470e31`), export the
pinned authoring package. Extract `server.js`, `ui.js` (the package's
`ui_code`), `rules.txt`, and `ui_instructions.txt` as text. Serialize
`boards.json`, `piece_types.json`, `strings.json`, `viewport.json`, the
approved examples and schemas (`unit_tests.json`), and the seven authored
translations (`translations.json`) as sorted two-space UTF-8 JSON. End each
file with a newline and apply `chase-the-ace-v3.patch` with `patch -p1` to
build v4.

The shorter table shows the active seat, named actions, lives, the previous
showdown, and both cards at the end. King-block feedback survives the end of
the round. New deals use the platform's match randomness to keep other
players' cards private. BuildPlay gives two players three lives, alternates
the opener, allows either player to swap with the other, and declares a
draw if both lose their last life on the same round.
[Published Chase the Ace v3](https://buildplay.fun/games/bcac053c-a452-49e7-8736-899302470e31/versions/3) ·
[Pagat's Cuckoo rules and tie variants](https://www.pagat.com/cuckoo/cuckoo.html)

For Laser Reflection v2, apply `laser-reflection-v1.patch` to the authoring
package pinned at v1 (`98088c5e-94f1-4509-b591-e49ab5811b2b`). Extract the UI
code as `ui.js` and the instructions as `ui_instructions.txt`. Serialize the
boards, piece types, strings, viewport and seven authored translations as
sorted, two-space UTF-8 JSON. The board highlights legal edits, marks matching
clues with checks, and traces beams through to their exits. Players can review
their own locked puzzle. The published two-player, fixed-stock rules and
200-edit cutoff are preserved. See [Board Game Arena's Reflection guide] for
the underlying optics and clue meanings.

[Board Game Arena's Reflection guide]: https://en.doc.boardgamearena.com/Gamehelplaserreflection

For Casino War v5, use the [current Casino War source](../declarative/card-table/casino-war.json)
or apply `casino-war-v4.patch` with `patch -p1` to the v4 authoring package.
Extract `server.js`, `ui.js` and `ui_instructions.txt` as text. Serialize
the boards, viewport, piece types, strings, existing approved examples and
schemas (`unit_tests.json`), and seven authored translations as sorted, two-space
UTF-8 JSON. End each file with a newline.

The solo game shows whose turn it is, labels the deal action, and keeps both
cards, the hand result and the scoreboard visible through match end and replay.
The server reports a win, loss or draw at hand ten. BuildPlay uses a fresh
52-card deck per hand and counts equal ranks as tied hands.
[Published BuildPlay variant](https://buildplay.fun/games/31cf7a90-88fd-4ace-94f5-099337eea572/versions/4)
· [New York State Gaming Commission Casino War rules](https://gaming.ny.gov/subchapter-b-casino-gaming-parts-5300-5330#page=352)

For Bo Bing v5 (`17611851-ae1f-4420-b479-fda58a057b08`), export the pinned
v4 authoring package. Extract `ui.js` (the package's `ui_code`) and
`ui_instructions.txt` as text. Serialize the boards, piece types, strings,
viewport and seven authored translations as sorted two-space UTF-8 JSON.
End each file with a newline and apply `bo-bing-v4.patch` with `patch -p1`.

The compact bowl shows six dice in two rows. The scoreboard names the
active player, and the last roll shows who rolled, the combination and the
points it added. The final roll and winner stay visible in replay. BuildPlay
uses the existing two-player race to 30 with one six-dice roll per turn
and a fixed scoring table headed by four 4s and two 1s.
[Published BuildPlay variant](https://buildplay.fun/games/17611851-ae1f-4420-b479-fda58a057b08/versions/4) ·
[Licheng District traditional rules](https://www.qzlc.gov.cn/zwgk/qzbm/wtly/whly/mjms/201401/t20140121_1340869.htm) ·
[Gold Cup Games scorecard](https://www.goldcup.games/bo-bing-bobng-mooncakes-game-bangyan-poah-ching-goan-pian-poah-tiong-chhiu/)

For Mangala v9 (`e7cb30e7-649f-4ea8-be24-5e45e1d71ecd`), export the
authoring package pinned at v8. Extract `server.js`, `ui.js` (the package's
`ui_code`), and `ui_instructions.txt` as text. Serialize the boards, viewport,
piece types, strings, approved examples and schemas (`unit_tests.json`),
and seven authored translations as sorted two-space UTF-8 JSON. End each file
with a newline and apply `mangala-v8.patch` with `patch -p1`.

The compact board identifies the active player, legal pits, and row scores.
Tapping a marked pit sows its stones. The final drop and captured pits stay
marked through replay and the result. The rules report a winner on departure.
BuildPlay uses 48 stones, alternating turns, and classic two-or-four backward
chain captures on either side, with row scoring when the next side is empty
or the 400-move limit is reached.
[Published v8](https://buildplay.fun/games/e7cb30e7-649f-4ea8-be24-5e45e1d71ecd/versions/8)
· [Digital Ludeme Project's historical record](https://ludii.games/data.php?keyword=Turkey)
· [Turkish Traditional Sports Federation tournament rules](https://shgm.gsb.gov.tr/Public/images/SGM/Federasyon/22116mangala.pdf#page=6)

For Tidepool Atlas v4, use the [current source](../declarative/tidepool_atlas.json)
or export the v3 authoring package pinned at
`2b51928a-f21c-44eb-b47e-9faef2016dca`. Extract `ui.js` and
`ui_instructions.txt` as text. Serialize the UI assets, boards, piece types,
strings and viewport, plus the seven authored translations, as sorted
two-space UTF-8 JSON using the field names as filenames. End each file with
a newline and apply `tidepool-atlas-v3.patch` with `patch -p1`.

The chart shows the current surveyor, flag, points and blank samples.
Tile placement previews cover both habitats, and marked rings show how many
edges match. Deep Vents keeps inspected faces private and marks the selected
sample before drawing the second. The seven-survey, 2–4 player reef variant
retains its scoring and optional Deep Vents rules.
[Published v3](https://buildplay.fun/games/2b51928a-f21c-44eb-b47e-9faef2016dca/versions/3)
· [Blue Orange's Dragomino rulebook](https://blueorangegames.eu/wp-content/uploads/2020/04/Dragomino-Rules-EN.pdf)

For Beacon Blackout v4 (`775281a7-70ca-4314-bf37-4a6ea12fdd33`), export
the pinned v3 authoring package. Extract `server.js` and `ui.js` as stored
and write `ui_instructions.txt` with a trailing newline. Serialize the boards,
piece types, strings, viewport and seven authored translations as sorted,
two-space UTF-8 JSON with a trailing newline. Decode the `bg` and `ring`
assets as SVG, add a newline between adjacent tags and at the end of each
file, and apply `beacon-blackout-v3.patch` with `patch -p1`. Re-encode the
four SVGs without the added newlines as base64 `image/svg+xml` data URIs
under their filename stems in the UI's assets. Restore the text and JSON
fields to the package, removing the trailing newline from the instructions.

Setup and each turn show the active engineer and the next available action.
The board distinguishes reachable fresh stations, held sensors, selected
profiles and profiles that can be ruled out. The end screen identifies the
faulty relay. Inspections require a face-down profile. Computer teammates
identify the fault when the team's signals leave one possible relay.
BuildPlay retains its cooperative relay theme, three storm speeds, movement
within the sensor total and memory-based signal review.
[Published v3](https://buildplay.fun/games/775281a7-70ca-4314-bf37-4a6ea12fdd33/versions/3)
· [Gamewright's Outfoxed! rules](https://gamewright.com/pdfs/Rules/OutFoxed-Rules-English.pdf)

For Nine Stars v5 (`ec8c2782-50aa-4f5d-a345-784ae7b3ce70`), export the
authoring package pinned at v4. Extract the UI code as `ui.js`. Serialize
the boards, piece types, strings, viewport, public-state flag and seven
authored translations as sorted, two-space UTF-8 JSON with trailing
newlines. Apply `nine-stars-v4.patch` with `patch -p1` and restore those
fields to the authoring package.

The compact board highlights selectable stars, shows whose turn it is,
and previews the star value and line bonus before confirmation. Gold and
Blue have distinct symbols. The scoreboard separates the line bonus from
the total, and an early ending has its own status. The two players claim
all nine weighted stars and earn +2 per completed line.
[Published v4 rules](https://buildplay.fun/games/ec8c2782-50aa-4f5d-a345-784ae7b3ce70/versions/4)
· [AtCoder's related Weighted Tic-Tac-Toe rules](https://atcoder.jp/contests/abc349/tasks/abc349_e?lang=en)

For Tidepool Atlas v5, apply `tidepool-atlas-v4.patch` to the pinned v4
authoring package using the same extracted files. The marked ring places
the tile in one tap. Its arrow points toward the second habitat, and the
number shows how many edges match.

For Aurora Stations v9, export the pinned v8 authoring package for
`ad4c812e-5583-4c29-b2ba-0ca75bc7fb5f`. Write the UI code to `ui.js`
and serialize the piece types, strings and seven authored translations as
sorted two-space UTF-8 JSON. Apply `aurora-stations-v8.patch` with `patch -p1`
and restore the four files to their package fields.

The board gives the opening roll its own button, enlarges the build and storm
targets, shows material changes alongside crew inventories and explains forced
storm moves and free builds. Numbered exchange slots distinguish offers with
the same material. The result shows the winning crew and seven completed
stations. BuildPlay uses orbital maps for two to four crews, a storm, linked
relays and stations, and the research leader's observatory bonus.
[Published v8](https://buildplay.fun/games/ad4c812e-5583-4c29-b2ba-0ca75bc7fb5f/versions/8)
· [CATAN Junior publisher rules](https://www.catan.com/sites/default/files/2026-03/catan_junior_rules_2ndEd_2600316.pdf)

For Cablecar Couriers v4 (`7ce0ab88-dd8c-42bc-992d-6859e1efebd0`), export
the authoring package pinned at v3. Write the UI code to `ui.js`. Serialize
the UI assets, piece types and strings plus the top-level translations and
UI instructions to `assets.json`, `piece_types.json`, `strings.json`,
`translations.json` and `ui_instructions.json`. Use sorted two-space UTF-8
JSON with trailing newlines. Apply `cablecar-couriers-v3.patch` with
`patch -p1` and restore those fields to the authoring package.

Setup identifies both the active crew and the chosen starter. Players tap
legal couriers or select the shelter or trolley to see its destinations.
The board identifies the start and summit, shows the last route and credits
each winning crew. BuildPlay keeps its short and long lines for two to four
crews, the shelter-assisted finishes and shared victories.
[Published v3](https://buildplay.fun/games/7ce0ab88-dd8c-42bc-992d-6859e1efebd0/versions/3)
· [Zoch’s Spinderella rules](https://cdn.simba-dickie-group.de/downloads/601105077/601105077_Spinderella_Regel-online_DE-EN-FR-IT.pdf)

For Thirty-one v9 (`0b35477f-4419-409d-b20e-328ecd839b02`), export the v8
authoring package. Write its server code, UI code and UI instructions to
`server.js`, `ui.js` and `ui_instructions.txt`. Serialize the boards, piece
types, strings, viewport, approved examples and schemas (`unit_tests.json`),
and seven authored translations as sorted two-space UTF-8 JSON. End each
file with a newline, apply `thirty-one-v8.patch` with `patch -p1` and restore
the fields to the package.

The compact table identifies the active player, labels legal draw sources,
marks the drawn card, distinguishes the best possible four-card score from
the three-card hand score, and reveals both scores at showdown. New deals
use the platform's seeded randomness and report a winner for an opening
blitz. BuildPlay plays one two-player Scat round with 30.5 for three of a
kind, a stand option after a knock, a showdown on stock exhaustion and a
draw on equal scores.
[Published v8](https://buildplay.fun/games/0b35477f-4419-409d-b20e-328ecd839b02/versions/8)
· [Pagat's draw-and-discard Scat rules](https://www.pagat.com/draw/scat.html)
· [Bicycle's widow variant](https://bicyclecards.com/how-to-play/thirty-one/)

For SOS v5 (`fe2ca717-19c3-4ab0-be80-4c11d869f1ff`), export the v4
authoring package. Write the server code, UI code and UI instructions to
`server.js`, `ui.js` and `ui_instructions.txt`. Serialize the UI's boards,
piece types, strings and viewport, plus the approved examples and schemas
(`unit_tests.json`) and the seven authored translations, as sorted two-space
UTF-8 JSON. End each file with a newline and apply `sos-v4.patch` with
`patch -p1`. Restore the changed fields and add `assets.json` as the UI's
assets.

The board shows whose turn it is, offers S and O above the legal cells, and
marks the latest placement, newly scored lines, and both final scores. The
computer avoids creating immediate scoring opportunities for its opponent
when it has a safer non-scoring move. BuildPlay plays two-player General SOS
on a fixed 7×7 board. Every completed SOS scores a point and earns another
turn if a square remains. High score wins and equal scores draw.
[Published v4](https://buildplay.fun/games/fe2ca717-19c3-4ab0-be80-4c11d869f1ff/versions/4)
· [Just Paper Games' General SOS rules](https://justpapergames.com/games/sos/)
· [Museums Victoria's archive of a traditional SOS variant](https://museumsvictoria.com.au/media/3794/australian-childrens-folklore-issue13-nov1987.pdf#page=7)

For Mancala (Kalah) v8 (`96189029-0cf8-401e-8320-50e08458cfe9`), export
the pinned v7 authoring package. Write `server.js`, `ui.js`, `rules.txt`
and `ui_instructions.txt` as text. Serialize the boards, piece types, strings,
viewport, approved examples and schemas (`unit_tests.json`), and seven
authored translations as sorted two-space UTF-8 JSON. End each file with a
newline, apply `mancala-kalah-v7.patch` with `patch -p1`, and restore the
fields to the package.

The compact board names the active player, highlights selectable pits, shows
sowing direction, marks the start and landing of the last move, and identifies
captures, bonus turns and final store totals. The four-stone Kalah rules keep
Player 1 as the starter, require stones opposite for capture, and immediately
sweep stones to their owners when either row empties.
[Published v7](https://buildplay.fun/games/96189029-0cf8-401e-8320-50e08458cfe9/versions/7)
· [Jaques of London’s Kalah rules](https://www.jaqueslondon.co.uk/blogs/posts/how-to-play-mancala-rules-setup-history)
· [Kalah Online’s capture and sweep rules](https://kalahonline.com/)

For Paper Soccer v8 (`27fa7868-caea-492e-a387-006d70d02eb9`), export the
v7 authoring package. Write the server code, UI code, rules and instructions
to `server.js`, `ui.js`, `rules.txt` and `ui_instructions.txt`. Serialize the
UI boards, piece types, viewport, strings and motion plus the seven authored
translations as sorted two-space UTF-8 JSON with trailing newlines. Use JSON
`null` for absent motion. Apply `paper-soccer-v7.patch` with `patch -p1`
and restore the changed fields.

The board identifies the active player and where each player scores, exposes
the legal kicks, and highlights the last segment. The result identifies a
goal, own goal, blocked ball or 120-kick draw. A fresh midpoint in the open
goal mouth passes the turn. Posts, walls and previously touched dots still
give a bounce. BuildPlay uses the traditional 8×10-square pitch with one
scoring point in each goal and a 120-kick draw limit.
[Published v7](https://buildplay.fun/games/27fa7868-caea-492e-a387-006d70d02eb9/versions/7)
· [Paper Football app rules](https://www.paper-football.com/home)
· [Paper Soccer app rules](https://paper.soccer/rules/)

For Blackjack Table v2 (`1f89dbe5-4ea8-4248-9637-c8afcdb43097`), export the
pinned v1 authoring package. Write its server code, UI code, rules and UI
instructions to `server.js`, `ui.js`, `rules.txt` and `ui_instructions.txt`.
Serialize the rest of `declarative_ui` as `presentation.json` and the seven
authored translations as `translations.json`. Use sorted two-space UTF-8 JSON
and a single trailing newline in every file. Apply `blackjack-table-v1.patch`
with `patch -p1` and restore the changed fields.

The table shows the current phase, acting seat, active hand and legal controls.
Round review shows the wager, cards, total and localized result for each hand.
The dealer settles natural blackjack before player actions and draws only when
a hand still needs comparison. Hitting or splitting to 21 closes that hand.
BuildPlay uses virtual chips, a one- or six-deck shuffle each round, same-rank
splits up to four hands, dealer stands on soft 17 and up to ten rounds.
[Published v1](https://buildplay.fun/games/1f89dbe5-4ea8-4248-9637-c8afcdb43097/versions/1)
· [Bicycle blackjack rules](https://bicyclecards.com/how-to-play/blackjack/)
· [Massachusetts Gaming Commission blackjack rules](https://massgaming.com/wp-content/uploads/RULES-Blackjack-4-9-26.pdf)

For Blackjack Table v3, export [pinned v2](https://buildplay.fun/games/1f89dbe5-4ea8-4248-9637-c8afcdb43097/versions/2)
as `server.js` with its original line endings and apply
[the wager validation repair](blackjack-table-v2-bet-bounds.patch) with
`patch -p1 --fuzz=0`. The server enforces the table's whole-chip wager
range. A stack below ten chips can still go all-in.

For Six Men’s Morris v10 (`98ce6990-74bf-49c9-a830-c11c0a4af1ee`), export
the pinned v9 authoring package. Write its server code, UI code and
instructions to `server.js`, `ui.js` and `ui_instructions.txt`. Serialize
the rest of `declarative_ui` as `presentation.json`, the approved
examples and schemas as `unit_tests.json`, and the seven authored
translations as `translations.json`. Use sorted, two-space UTF-8 JSON
and a single trailing newline in every file. Apply
`six-mens-morris-v9.patch` with `patch -p1` and restore the changed fields.

The board offers direct placement, tap and drag slides, and a separate
capture step even when only one target is eligible. It marks mills and
the last move, shows both players’ reserves, and explains the result.
The computer prioritizes an immediate win over a repetition draw claim.
This edition keeps the two-square, six-piece game without flying and
retains BuildPlay’s published draw rules.
[Published v9](https://buildplay.fun/games/98ce6990-74bf-49c9-a830-c11c0a4af1ee/versions/9)
· [BEAD’s Six Men’s Morris rules](https://www.bead.game/games/traditional/six-men-s-morris)
· [UC Berkeley GamesCrafters](https://gamescrafters.berkeley.edu/games.php?game=ninemensmorris)

For Shisima v7 (`95fba15d-bd9c-44b4-a392-0178839eb7c4`), export the
pinned v6 authoring package. Write the server code, UI code and instructions
to `server.js`, `ui.js` and `ui_instructions.txt`. Serialize the rest of
`declarative_ui` as `presentation.json`, the approved examples and schemas
as `unit_tests.json`, and the seven authored translations as
`translations.json`. Use sorted two-space UTF-8 JSON and a single trailing
newline in every file. Apply `shisima-v6.patch` with `patch -p1` and restore
the changed fields.

The compact octagon aligns the paths and points and supports tap-to-slide
and drag. It identifies the active player, legal sources and destinations,
the last slide, and the result. Stable stone IDs preserve motion in replay,
and the rules report an explicit outcome on forfeit. Play keeps the published
two-player ring and spokes, three in a line through the centre, and the
threefold repetition and 200-slide draw rules.
[Published v6](https://buildplay.fun/games/95fba15d-bd9c-44b4-a392-0178839eb7c4/versions/6)
· [Children’s Museum Houston](https://www.cmhouston.org/games/shisima)
· [Paukwa](https://www.paukwa.or.ke/story-series/kegames/shisima/)
· [NewVenture Games](https://newventuregames.com/products/shisima)

For Schwimmen v2 (`b16a2e36-123f-4a70-a00e-c7731142e338`), use the
[current authored package](../declarative/schwimmen.json) or export the
pinned v1 authoring package. Write the server code, UI code, rules and UI
instructions to `server.js`, `ui.js`, `rules.txt` and `ui_instructions.txt`.
Serialize the rest of the UI package as `presentation.json` and the seven
authored translations as `translations.json`. Use sorted two-space UTF-8 JSON
and a single trailing newline in each extracted file. Apply
`schwimmen-v1.patch` with `patch -p1` and restore the changed fields.

The compact table identifies the dealer and active player, labels the unseen
spare hand, and lets players confirm a marked pair before exchanging it.
It shows life losses, the last hand's scores and reason, and both final
hands. Passing respects the 60-turn safety limit. A knock still gives the
other player one final turn. BuildPlay uses two players, three lives each,
a 20-point minimum to knock, Feuer, and the published rank and suit tiebreaks.
[Published v1](https://buildplay.fun/games/b16a2e36-123f-4a70-a00e-c7731142e338/versions/1)
· [TS Spielkarten rules](https://ts-spielkarten.de/wp-content/uploads/2024/07/schwimmen-spielregeln-ts-spielkarten.pdf)
· [Pagat rules and variants](https://www.pagat.com/commerce/schwimmen.html)

For Onitama v6 (`d7967539-2c46-45fe-a12a-0687bc055681`), export the
pinned v5 authoring package. Write the UI source and instructions to
`ui.js` and `ui_instructions.txt`. Serialize the remaining declarative
UI as `presentation.json` and the seven authored translations as
`translations.json`, using sorted two-space UTF-8 JSON. End each file with
a newline, apply `onitama-v5.patch` with `patch -p1`, and restore the fields.
The presentation is also available in the [authored package](../declarative/onitama.json).

The board names the active side, aligns cards with their move diagrams,
and supports selecting a card and pawn in either order. It distinguishes
captures from empty destinations, outlines the last move, and identifies
whether a win came from capture or reaching the opposing temple. BuildPlay
uses the base game's five-card deal and exchange with a 500-turn draw limit.
[Published v5](https://buildplay.fun/games/d7967539-2c46-45fe-a12a-0687bc055681/versions/5)
· [Arcane Wonders rulebook](https://www.arcanewonders.com/eu/wp-content/uploads/sites/6/2024/06/Onitama-Rulebook.pdf)

For Onitama v7, extract `ui.js` and `presentation.json` in the same way
from the [pinned v6 package](https://buildplay.fun/games/d7967539-2c46-45fe-a12a-0687bc055681/versions/6)
and apply `onitama-v6.patch`. Card diagrams use noninteractive labels so
the renderer exposes a single selection control per playable card.

For Konane v7 (`0c1abcbd-4c84-4925-a796-322ef22ea593`), export the
pinned v6 authoring package. Write the server and UI source, description,
rules and UI instructions to `server.js`, `ui.js`, `description.txt`,
`rules.txt` and `ui_instructions.txt`. Serialize the rest of
`declarative_ui` as `presentation.json`, the tutorial as `tutorial.json`,
the approved examples and schemas as `unit_tests.json`, and the seven
authored translations as `translations.json`. Use sorted two-space UTF-8
JSON and a trailing newline in every file. Apply `konane-v6.patch` with
`patch -p1` and restore the changed fields.

The wider checkerboard names the active player and stone color. Highlighted
stones open the two gaps. Players tap or drag a movable stone to a landing.
Farther landings play the complete straight jump path, with its capture count
shown after selecting the stone. The board marks the last move and captured squares,
animates accepted jump paths in replay, and shows who won and why. The rules
report the winner even when no tokens are at stake. The two-player 8×8 variant
uses Black's center-or-corner opening, White's adjacent removal, optional
straight multi-jumps, and a loss for the first side without a jump.
[Published v6](https://buildplay.fun/games/0c1abcbd-4c84-4925-a796-322ef22ea593/versions/6)
· [UC Berkeley GamesCrafters](https://gamescrafters.berkeley.edu/games.php?game=konane)
· [Ludii 8×8 rules](https://ludii.games/variantDetails.php?keyword=Konane&variant=1630)
· [Bishop Museum](https://news.bishopmuseum.org/releases/bishop-museum-hosts-first-statewide-konane-tournament-in-modern-history)

For Pentago v5 (`0689bc72-ffd9-4be7-a15e-5455bb8ed728`), use the
[authored package](../declarative/pentago.json) or export the pinned v4
authoring package. Write the UI code, server code and instructions to
`ui.js`, `server.js` and `ui_instructions.txt`. Serialize the rest of
`declarative_ui` as `presentation.json`, the approved examples and schemas
as `unit_tests.json`, and the seven authored translations as
`translations.json`. Use sorted two-space UTF-8 JSON and one trailing
newline per file. Apply `pentago-v4.patch` with `patch -p1` and restore the
changed fields.

The board groups both arrows beside the plate they rotate, offers a
cancellable marble preview and marks the last twist and winning marbles.
The game distinguishes a board draw from a match ended by the platform.
The published variant requires a twist each turn. Five on placement takes
precedence, and the rotating player wins if a twist gives both players five.
[Published v4](https://buildplay.fun/games/0689bc72-ffd9-4be7-a15e-5455bb8ed728/versions/4)
· [Mindtwister USA rules](https://fgbradleys.com/wp-content/uploads/rules/Pentago.pdf)
· [Publisher rule sheet](https://www.spielezar.ch/modules/genzo_zar/views/pdf/spielregeln-pentago.pdf)

For Three Men's Morris v8 (`a4f9e4da-c1ca-491f-8c8b-66857a7ce4f7`), export
the pinned v7 authoring package. Write the server code, UI code and
instructions to `server.js`, `ui.js` and `ui_instructions.txt`. Serialize
the rest of `declarative_ui` as `presentation.json`, the approved examples
and schemas as `unit_tests.json`, and the seven authored translations as
`translations.json`. Use sorted two-space UTF-8 JSON and one trailing newline
per file. Apply `three-mens-morris-v7.patch` with `patch -p1` and restore
the changed fields.

The compact 3×3 board highlights playable points and pieces, names the active
player, and shows both reserves during placement. Tap an empty point to place,
or select a piece and tap an empty destination to move. The board marks the
last move and the winning mill. Stable piece IDs support replay, the rules
report an explicit result on forfeit, and the computer blocks an immediate
mill when it has a safe reply. Play preserves three pieces per side, movement
to any vacant point, wins on rows, columns and diagonals, and the draw after
40 moves in the movement phase.
[Published v7](https://buildplay.fun/games/a4f9e4da-c1ca-491f-8c8b-66857a7ce4f7/versions/7)
· [National Park Service](https://www.nps.gov/morr/learn/kidsyouth/3-men-s-morris.htm)
· [Advanced Mathematics Support Programme](https://meirezblobs.blob.core.windows.net/22847ebd-67f2-4007-3bab-08dcdc863398/AMSP-maths-games-from-around-the-world-teacher-notes.pdf#page=13)

For Patolli v10 (`b3ed58bc-d084-409d-b8d7-1a8a905fd222`), export the pinned
v9 authoring package. Write its server code, UI code and UI instructions to
`server.js`, `ui.js` and `ui_instructions.txt`. Serialize the rest of
`declarative_ui` as `presentation.json`, the approved examples and schemas
as `unit_tests.json`, and the seven authored translations as
`translations.json`. Use sorted two-space UTF-8 JSON and one trailing
newline per file. Apply `patolli-v9.patch` with `patch -p1` and restore the
changed fields.

The shared route numbers all 52 squares and shows starts, capture squares,
tolls and extra throws. Players choose from highlighted markers and preview
the landing before confirming. The board distinguishes the current throw
from the last action and names the reason a match ended. A forfeit reports
its winner even with no token stake. BuildPlay retains its two-player
reconstruction with six markers each, five beans, fixed route effects,
exact finishes, treasures and the 150-action cap.
[Published v9](https://buildplay.fun/games/b3ed58bc-d084-409d-b8d7-1a8a905fd222/versions/9)
· [Florentine Codex, book 8, folio 18v](https://florentinecodex.getty.edu/book/8/folio/18v)
· [The Ringling Museum’s Patolli account](https://emuseum.ringling.org/objects/details.detail.detailactions.detailviewreportscontroller%3Ageneratereport/2/Objects/3514842?sid=wE4s5ORrKoiqJ4al&t%3Aac=24926#page=1)
· [Ancient Games’ playable reconstruction](https://ancient.games/pages/patolli)

For Pallanguzhi v7 (`d50b020c-1e2d-4fb9-a734-775e4248df43`), export the
pinned v6 authoring package. Write the server and UI code and the UI
instructions to `server.js`, `ui.js` and `ui_instructions.txt`. Serialize
the rest of the declarative UI as `presentation.json`, the approved examples
and schemas as `unit_tests.json`, and the seven authored translations as
`translations.json`. Use sorted two-space UTF-8 JSON and one trailing
newline per file. Apply `pallanguzhi-v6.patch` with `patch -p1` and restore
the fields.

The compact board labels each row and its captured count, marks the
counterclockwise route and legal pits, and offers a cancellable sow
confirmation with the shell count. The last sow marks the start, landing and
captures, and the final scene explains the outcome. Either player wins
when their captured count reaches 43 at the end of a turn, including when
the waiting player gets there through pasu. The rules report results with
a zero-token pot. BuildPlay keeps seven pits per side, six shells per pit,
relay sowing, capture beyond a gap, immediate four-shell pasu for the
pit owner and one round with its 300-turn limit.
[Published v6](https://buildplay.fun/games/d50b020c-1e2d-4fb9-a734-775e4248df43/versions/6)
· [Funskool relay rules](https://www.funskoolindia.com/wp-content/uploads/2024/09/Mancala-Instructions.pdf#page=2)
· [Centre for Contemporary Folklore](https://centreforcontemporaryfolklore.org/2025/05/02/traditional-games-of-tamil-nadu/)
· [Pallanguzhi rule guide](https://www.pallanguzhi.com/how-to-play-pallanguzhi)

For Checkers v7, export the [pinned v6 authoring package][checkers-v6].
Write the server code, UI code and UI instructions to `server.js`, `ui.js`
and `ui_instructions.txt`. Serialize the declarative UI without `ui_code`,
the seven authored translations and the approved examples with schemas as
`presentation.json`, `translations.json` and `unit_tests.json`. Use sorted
two-space UTF-8 JSON and one trailing newline per file. Apply
`checkers-v6.patch` with `patch -p1` and restore the changed fields.

The board names the active player, outlines legal checkers, distinguishes
jump destinations, and marks the last move and capture. Results distinguish
elimination, immobilization and a draw. The rules report the outcome even
with a zero-token pot. BuildPlay follows English draughts movement, mandatory
captures, completed jump sequences and promotion that ends the turn. Blue
starts against Red. The game draws automatically after 80 consecutive
plies without a capture or an uncrowned piece advancing. Tournament
repetition claims are outside this variant. [WCDF rules][checkers-wcdf]

[checkers-v6]: https://buildplay.fun/games/04aad4ba-8cf6-4dd5-8d65-9dead4dab5ee/versions/6
[checkers-wcdf]: https://wcdf.net/rules/rules_of_checkers_english.pdf

For Royal Game of Ur v10 (`c147e88e-6922-4044-8d99-90d48709022b`), export the
pinned v9 authoring package. Write the server and UI code, rules and UI
instructions to `server.js`, `ui.js`, `rules.txt` and `ui_instructions.txt`.
Serialize the rest of the declarative UI, the seven authored translations,
and the existing examples and schemas as `presentation.json`,
`translations.json` and `unit_tests.json`. Use sorted, two-space UTF-8 JSON
and a single trailing newline in all files. Apply `royal-game-of-ur-v9.patch`
with `patch -p1` and restore the changed fields.

The numbered track follows the physical path. Separated reserve pieces,
highlighted sources and marked drop destinations support tap and drag. The
board names the active player, shows the current throw and latest skipped
throw, and marks and animates the latest move and capture. It identifies
bearing off, the move limit, and forfeits in the result. This Finkel-derived
variant keeps seven pieces, automatic throws, exact bear-off, one piece from
each side on the safe central rosette, and the 150-move safeguard.
[Pinned v9](https://buildplay.fun/games/c147e88e-6922-4044-8d99-90d48709022b/versions/9)
· [Irving Finkel at the British Museum](https://www.youtube.com/watch?v=2ti53r9WzYw)
· [RoyalUr rules](https://royalur.net/rules)

For Royal Game of Ur v11, extract `ui.js`, `presentation.json` and
`translations.json` from the [pinned v10 authoring package](https://buildplay.fun/games/c147e88e-6922-4044-8d99-90d48709022b/versions/10)
using the same format. Apply `royal-game-of-ur-v10.patch` with `patch -p1`.
Reserve pieces with the same roll share one destination marker. The
last-move message identifies a rosette landing even when it ends the match.

### Score-sheet and detective-note spacing

Kismet v11 moves both score-section headings clear of the first category in
each section. Apply [kismet-v10.patch](kismet-v10.patch) to the published v10
`ui.js` export.

Clue Master Detective v7 separates the wrapped Room notes from the seat rows
and recent suggestions. Apply
[clue-master-detective-v6-notes.patch](clue-master-detective-v6-notes.patch) to
the published v6 `ui.js` and `viewport.json` exports.

### Bulls and Cows v4

Export the [pinned v3 authoring package][bulls-and-cows-v3]. Write
`declarative_ui.ui_code` to `ui.js`. Write the rest of `declarative_ui`
and the seven authored translations to `presentation.json` and
`translations.json` in sorted, two-space UTF-8 JSON. End each file with a
newline and apply `bulls-and-cows-v3.patch` with `patch -p1`.

The keypad and draft sit above the guess history. The history shows numeric
bull and cow counts and highlights the latest guess. The board names whose
turn it is, explains the final chance to tie, and reveals both codes on a
played-out duel. External match endings have their own status. BuildPlay
uses distinct digits, including leading zero, and gives each seat ten
guesses at a house-generated code. In a duel, the second seat gets one
chance to tie after the first seat cracks its code. See the [Maplesoft game
rules][bulls-and-cows-maple] and the [ACM contest rules][bulls-and-cows-acm]
for the underlying scoring.

[bulls-and-cows-v3]: https://buildplay.fun/games/83e1f741-be5a-4951-943d-818a019bbb5d/versions/3
[bulls-and-cows-maple]: https://www.maplesoft.com/support/help/Maple/view.aspx?path=MathApps/BullsAndCows
[bulls-and-cows-acm]: https://codeforces.com/gym/101411/attachments/download/5632/20092010-acmicpc-neerc-western-subregional-contest-en.pdf#page=2

For Pendulum Foundry v4, export the UI code and instructions from the
[pinned v3 package][pendulum-foundry-v3] as `ui.js` and
`ui_instructions.txt`. Serialize the rest of `declarative_ui` and the seven
authored translations as `presentation.json` and `translations.json`. Use
sorted two-space UTF-8 JSON with one trailing newline per file. Apply
`pendulum-foundry-v3.patch` with `patch -p1`.

The compact rack marks open sockets and the shaft to spin, identifies the
active artisan and both seal supplies, shows what the last spin did, and
outlines winning seals. The two-player adaptation of Hasbro F5750 uses Open
and Split modes, one weighted seal per player, simulated spin physics,
a two-rotation minimum, and a full-rack draw. When both artisans complete
a line on the same spin, the opponent of the spinner wins.
[Hasbro F5750][pendulum-hasbro] · [Hasbro's printed instructions][pendulum-rules]

[pendulum-foundry-v3]: https://buildplay.fun/games/882fad40-0f0d-4b95-a3bf-1efe06e50225/versions/3
[pendulum-hasbro]: https://consumercare.hasbro.com/en-ca/product/connect-4-spin-game-features-spinning-connect-4-grid-game-for-2-players-strategy-game-for-families-and-kids-8-and-up/EE81E52E-AED6-481D-B6FC-A3D9A7B60981
[pendulum-rules]: https://m.media-amazon.com/images/I/B1PEWOZdYRL.pdf

For Pendulum Foundry v5, extract `ui.js` from the
[pinned v4 package][pendulum-foundry-v4] with one trailing newline and apply
`pendulum-foundry-v4.patch` with `patch -p1`. Long display names use a
shorter label on the rack to keep the adjacent reserves readable.

[pendulum-foundry-v4]: https://buildplay.fun/games/882fad40-0f0d-4b95-a3bf-1efe06e50225/versions/4

### Fresco v2

Export the [pinned v1 game](https://buildplay.fun/games/43ea2734-dec0-4999-816c-27166948f01c/versions/1).
Write `declarative_ui.ui_code` to `ui.js` and serialize the rest of that
object and the seven authored translations as `presentation.json` and
`translations.json`. Use sorted two-space UTF-8 JSON and end each file with a
newline. Apply `fresco-v1.patch` with `patch -p1`.

The compact board names the current phase and Leonardo’s controller, checks
apprentice allocations while they are edited, and marks selectable tiles and
booths. Purchase, restoration and work options show their costs and effects.
The scoreboard marks the active painter or final winners and shows the cash
conversion at the end. The original base-game implementation includes the
alternating Leonardo controller in two-player games. [Queen Games rulebook](https://rules.queen-games.com/fresco_en.pdf)

### Bastra v2

Export the [pinned v1 authoring package][bastra-v1]. Write server rules, UI
code and UI instructions to `server.js`, `ui.js` and
`ui_instructions.txt`. Serialize the rest of the declarative UI, seven
authored translations, and existing examples and schemas as
`presentation.json`, `translations.json` and `unit_tests.json` in sorted
two-space UTF-8 JSON. Use one trailing newline per file. Apply
`bastra-v1.patch` with `patch -p1` to reconstruct the updated fields.

The compact table previews the server's automatic captures before play and
marks the cards affected. It names the active player, shows the last play
and breaks down card points, Bastra bonuses and the majority bonus at the
end. A platform-ended match has its own status. BuildPlay uses Egyptian
capture and scoring rules for two players over one deal, with four-card
hands, automatic match and sum captures, Jack and 7♦ sweeps, and a draw on
equal scores. [Pagat’s rules][bastra-pagat] · [Clearwave’s rules][bastra-clearwave]

[bastra-v1]: https://buildplay.fun/games/515b2eec-7f69-459f-a6b4-6f667dfa54b5/versions/1
[bastra-pagat]: https://www.pagat.com/fishing/basra.html
[bastra-clearwave]: https://gamenight.clearwaveapps.com/play/basra/

### Boggle v5

From [pinned v4](https://buildplay.fun/games/7ef83fe8-54d9-4e5b-aedc-3a22ea3a7bae/versions/4),
write the declarative UI code and game logic rules to `ui.js` and
`rules.txt`. Extract the presentation's boards, piece types, strings and
viewport into their matching JSON files. Write the seven authored locales
without synthesized English to `translations.json`, and write the tutorial's
HTML and text to `tutorial.json` as `html` and `text`. Use sorted two-space
UTF-8 JSON and one trailing newline per file. Apply `boggle-v4.patch` with
`patch -p1`.

The shorter board shows the current word and traces its route, gives distinct
feedback for duplicate and out-of-list words, and uses the acting player's
claim count in pass-and-play. BuildPlay takes turns claiming words once per
match, with a ten-claim limit per player and consecutive passes ending the
hunt. It uses classic 4×4 adjacency and length-based scoring for its English
word list. [Hasbro rules](https://www.hasbro.com/common/instruct/40960.pdf)

### Kingdomino v2

Export the [pinned v1 authoring package][kingdomino-v1]. Write declarative UI
code and server rules to `ui.js` and `server.js`. Serialize the UI's
`boards`, `piece_types`, `strings` and `viewport` to their corresponding
JSON files. Serialize `ui_instructions`, the seven authored `translations`
and the existing `unit_tests` to their corresponding JSON files. Use sorted
keys, two-space UTF-8 JSON and one trailing newline per file. Apply
`kingdomino-v1.patch` with `patch -p1`.

BuildPlay uses the original 5×5 rules for two to four players and a solo
mode with an internal opponent using the two-player setup. The next draft
row appears after the opening draft. The compact board shows the current
phase, available claims, legal placement anchors, both domino halves in the
preview, running scores and final tie-break totals. The rules report match
outcomes and settle ties among eligible human winners. [Blue Orange rulebook][kingdomino-rules]

[kingdomino-v1]: https://buildplay.fun/games/41e87142-1640-4de7-9bc2-2b8ca33d038c/versions/1
[kingdomino-rules]: https://blueorangegames.eu/wp-content/uploads/2023/04/Kingdomino-Rules-EN.pdf

### Beetle v2

Export the [pinned v1 authoring package][beetle-v1]. Write the UI code to
`ui.js`. Serialize the rest of the declarative UI and the seven authored
translations as `presentation.json` and `translations.json`. Use sorted
two-space UTF-8 JSON and one trailing newline per file. Apply
`beetle-v1.patch` with `patch -p1` and restore the changed fields.

The board names the active player and last roller, gives the reason a roll
couldn't add a part, and highlights the new part when identified. A compact
dice guide and part totals show what each beetle still needs. The finished
board distinguishes completing a beetle from an external match ending.
BuildPlay plays one two-person race with a single roll per turn and automatic
placement under the 14-part winged Beetle Drive rules. [Buglife rules][beetle-buglife]
· [Worcestershire Wildlife Trust rules][beetle-wildlife]

[beetle-v1]: https://buildplay.fun/games/872da4b4-8d18-45e6-92d9-002cadd67f26/versions/1
[beetle-buglife]: https://cdn.buglife.org.uk/2022/09/BeetleDrive.pdf
[beetle-wildlife]: https://www.worcswildlifetrust.co.uk/sites/default/files/2020-04/Beetle%20drive.pdf

### Cuarenta v3

Export `server.js`, `ui.js`, `ui_instructions.txt` and `presentation.json`
from [pinned v2][cuarenta-v2]. Omit `ui_code` from the presentation and omit
the synthesized English entry from `translations.json`. Take `unit_tests.json`
from the [v2 authoring source][cuarenta-source]. Write sorted two-space UTF-8
JSON and end each file with a newline. Apply
[`cuarenta-v2.patch`](cuarenta-v2.patch) with `patch -p1`. Maintain the
dedicated renderer in [the Cuarenta package](../declarative/cuarenta.json).

BuildPlay plays the two-player [Pagat rules][cuarenta-rules] with automatic
sequence captures and ronda bonuses, and a maximum of two hands. The board
shows whose turn it is, valid capture choices, which sequence cards go with
the capture, the last play and points awarded, and the match result. The
opening deal reports the winner to the Portal when it produces four of a kind.

[cuarenta-v2]: https://buildplay.fun/games/4e4ac052-9de3-49ac-b43f-9c67b249d720/versions/2
[cuarenta-source]: https://github.com/yoav-zibin/course/blob/3be5a76/games/declarative/cuarenta.json
[cuarenta-rules]: https://www.pagat.com/fishing/cuarenta.html

### Card tables, seed motion, and pair feedback

| Game | Base version | Published version | Patch |
| --- | ---: | ---: | --- |
| Crazy Eights | 8 | 9 | [crazy-eights-v8-table.patch](crazy-eights-v8-table.patch) |
| Old Maid | 5 | 6 | [old-maid-v5-table.patch](old-maid-v5-table.patch) |
| Oware | 6 | 7 | [oware-v6-seeds.patch](oware-v6-seeds.patch) |
| Six-Card Golf | 7 | 8 | [six-card-golf-v7-table.patch](six-card-golf-v7-table.patch) |
| Casino War (Deck Duel) | 1 | 2 | [casino-war-deck-duel-v1-table.patch](casino-war-deck-duel-v1-table.patch) |
| Hearts | 6 | 7 | [hearts-v6-table.patch](hearts-v6-table.patch) |
| Memory pairs | 6 | 7 | [memory-pairs-v6-reveal.patch](memory-pairs-v6-reveal.patch) |
| Blackjack | 8 | 9 | [blackjack-v8-table.patch](blackjack-v8-table.patch) |
| Michigan | 6 | 7 | [michigan-v6-table.patch](michigan-v6-table.patch) |
| War | 5 | 6 | [war-v5-table.patch](war-v5-table.patch) |
| Cuarenta | 1 | 2 | [cuarenta-v1-table.patch](cuarenta-v1-table.patch) |

Export each pinned base package and apply its patch from the exported directory.
The patch uses `ui.js` and, where needed, `server.js`, `boards.json`,
`viewport.json`, `piece_types.json`, and `unit_tests.json`. Encode the
JSON files as UTF-8 with two-space indentation and sorted keys.

For Casino War (Deck Duel) v3, export the reducer from
[pinned v2](https://buildplay.fun/games/06d707ec-2f9b-42a8-84f7-780a10009b79/versions/2)
as `ui.js`, the rest of the declarative package as `presentation.json`,
the translations without synthesized English as `translations.json`, and
the game UI rules as `ui_instructions.txt`. Sort JSON keys, use two-space
indentation and add a final newline to each file. Apply
[casino-war-deck-duel-v2.patch](casino-war-deck-duel-v2.patch) with `patch -p1`.
The shorter table marks the active deck, retains both ranks until the
next battle, and counts any outstanding face-up card in the table total.
Deck Duel uses the split deck and rank comparison described by
[Bicycle's War rules](https://bicyclecards.com/how-to-play/war/). It banks won
cards separately and sets aside up to three cards per player on a tie.

The public Miscellaneous category retains Dragonimo and Star Count. Nine Stars
(Demo), Solo Countdown (deployment check), and Tap to 10 (TEST GAME) were
unpublished. Their stored versions and existing matches were retained. The
separate Nine Stars listing remains available.

### Vint v2

Export the [pinned v1 authoring package][vint-v1]. Save the game and UI
JavaScript as `server.js` and `ui.js`, and save the remaining declarative UI,
the seven authored translations and the existing examples and schemas as
`presentation.json`, `translations.json` and `unit_tests.json`. Save the
rules and interface instructions to `rules.txt` and `ui_instructions.txt`.
Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply
`vint-v1.patch` with `patch -p1`.

The new table identifies the two partnerships, counts down to the end of the
auction, highlights legal cards, and shows the completed trick and its winner.
The final board reports the server's scores and the defenders' undertrick bonus.
Computer trump selection now weighs suit length and high cards. BuildPlay
keeps one deal, a trick-target auction followed by a separate trump choice,
a forced seven-trick contract after four opening passes, and a first lead by
the bidder. Auction closure after twelve consecutive passes and basic trick
and undertrick scoring follow [Pagat's translation of the 1886 rules][vint-rules].

[vint-v1]: https://buildplay.fun/games/52ad8dbd-6acf-4dd7-ae21-a4eceec98c8c/versions/1
[vint-rules]: https://www.pagat.com/auctionwhist/vint.html

### Vint v3

Write the UI code from [pinned v2][vint-v2] to `ui.js` and apply
`vint-v2.patch` with `patch -p1`. Only legal cards advertise a tap action.
Unplayable cards, cards already on the table, and decorative highlights
are passive. Legal plays dispatch directly from the visible card.

[vint-v2]: https://buildplay.fun/games/52ad8dbd-6acf-4dd7-ae21-a4eceec98c8c/versions/2

### Lost Cities (Single Round) v2

Export the reducer and rules from [pinned v1](https://buildplay.fun/games/ffd96f36-90fb-4ef4-87db-1d8f75e6a409/versions/1)
as `ui.js` and `server.js`, the remaining board specification as
`presentation.json`, and the seven authored locales as `translations.json`.
Use sorted two-space UTF-8 JSON and one final newline for each file. Apply
[the repair](lost-cities-single-round-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the authored board with
`python3 tools/build_archived_expeditions.py lost_cities_single_round`.

The board highlights the matching legal route and discard pile, then the
available draws. It names the acting player and shows the last action, both
scores and the reason the round ended. The rules expose only the top of
each discard pile while retaining the full stacks for future draws.
BuildPlay keeps its five colors, single round, number cards, flat expedition
cost and 128-turn limit. The
[Thames & Kosmos manual](https://cdn.shopify.com/s/files/1/0104/6331/3977/files/691821_LC_Card_Game.pdf?v=1780594003#page=3)
documents the base game's play, draw and discard visibility rules.

### 3 Minute Chess v2

Export [pinned v1][three-minute-chess-v1] as `server.js`, `ui.js`,
`rules.txt`, and `ui_instructions.txt`. Save the remaining declarative UI
and seven authored translations as `presentation.json` and
`translations.json`. Sort JSON keys and use two-space UTF-8 indentation.
End every file with one newline. Apply [three-minute-chess-v1.patch](three-minute-chess-v1.patch)
with `patch -p1`. The complete example is [three_minute_chess.json](../declarative/three_minute_chess.json).

The board marks playable pieces, legal destinations, the checked king,
and the last move. It shows the active color and explains the final result.
Promotion names are localized, and resignation has a confirmation. The
rules recognize dead positions with any number of bishops confined to one
square color, validate square coordinates before conversion, and use legal
moves to resolve notation ambiguity. BuildPlay uses 3+0 chess with automatic
threefold and 50-move draws and a 400-half-move cap. [FIDE Laws of Chess][three-minute-chess-rules]

[three-minute-chess-v1]: https://buildplay.fun/games/a2e9e477-2404-4ec1-afe0-f24940d87f61/versions/1
[three-minute-chess-rules]: https://handbook.fide.com/chapter/E012023

### 3 Minute Chess (Declarative) v2

Export the import package for [pinned v1][three-minute-chess-declarative-v1].
Write `server_code` as `server.js` and `declarative_ui.ui_code` as `ui.js`.
Write the rest of `declarative_ui` as `presentation.json`. Export the seven
authored locales as `translations.json`, `tutorial` as `tutorial.json` and
`unit_tests` as `unit_tests.json`. Write `description`, `rules`, and
`ui_instructions` to their corresponding `.txt` files. Use two-space
indentation with sorted keys for UTF-8 JSON and one final newline in each file.
Apply [three-minute-chess-declarative-v1.patch](three-minute-chess-declarative-v1.patch)
with `patch -p1 --fuzz=0` and restore the changed fields to the package.

This listing uses the board and localized prompts from [3 Minute Chess
v2](../declarative/three_minute_chess.json) with its original row-and-file
moves and board views. Its server records the outcome of free games, handles
same-color bishop dead positions, and uses legal moves to disambiguate the
move log. It retains 3+0 clocks, automatic draws at threefold repetition
and 50 moves per side, and the 400-half-move cap.

[three-minute-chess-declarative-v1]: https://buildplay.fun/games/0c132f65-680c-4259-a9cd-9bb148f27893/versions/1

### Tic-tac-toe 4x4 v2

Export the [pinned v1 package][tic-tac-toe-4x4-v1]. Write the rules engine
and presentation reducer to `server.js` and `ui.js`. Serialize the rest of
`declarative_ui`, the seven authored translations, and the approved examples
with their schemas to `presentation.json`, `translations.json`, and
`unit_tests.json`. Use sorted two-space UTF-8 JSON and one trailing newline.
Apply [tic-tac-toe-4x4-v1.patch](tic-tac-toe-4x4-v1.patch) with `patch -p1`.
The authored package is in [tic_tac_toe_4x4.json](../declarative/tic_tac_toe_4x4.json).

The board identifies whose mark is next, aligns tap targets with empty squares,
keeps the latest move visible, and highlights every completed winning line.
X starts. Four identical marks in a row, column, or long diagonal win. A full
board with no winning line draws. [UC Irvine Math CEO][tic-tac-toe-4x4-uci]

[tic-tac-toe-4x4-v1]: https://buildplay.fun/games/71cce990-0a7f-4025-8335-ba862ff4131a/versions/1
[tic-tac-toe-4x4-uci]: https://sites.ps.uci.edu/mathceo-old/meeting-3/tic-tac-toe/4/

### Glen More v2

Export the [pinned v1 package][glen-more-v1]. Write the presentation reducer
to `ui.js` and the English interface instructions to `ui_instructions.txt`.
Save the rest of `declarative_ui` as `presentation.json` and the seven
authored translations as `translations.json`. Use sorted two-space UTF-8
JSON and one trailing newline per file. Apply
[glen-more-v1.patch](glen-more-v1.patch) with `patch -p1`. The authored package
is [glen_more.json](../declarative/glen_more.json).

The board identifies the active clan, highlights available action spots,
explains blocked actions, and shows the last placement. Resource panels
show current points, the potential resource bonus, and the final total.
BuildPlay uses a five-round worker-placement adaptation for two to four
players. The [alea rulebook][glen-more-rules] describes the original
tile-track game.

[glen-more-v1]: https://buildplay.fun/games/c035f00d-1dda-43aa-8991-2946a936ab2e/versions/1
[glen-more-rules]: https://tesera.ru/images/items/21484/Game_365_gameRules.pdf

### Sugoroku v2

Export the [pinned v1 package][sugoroku-v1]. Write the rules engine and
presentation reducer to `server.js` and `ui.js`, and the English interface
instructions to `ui_instructions.txt`. Save the rest of `declarative_ui`,
the seven authored translations, and the approved examples with their schemas
to `presentation.json`, `translations.json`, and `unit_tests.json`.
Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply
[sugoroku-v1.patch](sugoroku-v1.patch) with `patch -p1`.
The authored package is [sugoroku.json](../declarative/sugoroku.json).

The board gives each point a larger tap area, marks legal origins and
destinations, shows each player's checkers at home and on the bar, and keeps
the last action and the reason for the result visible. A winning move is
legal even if it leaves an unused die. BuildPlay keeps two moves on doubles,
an immediate win for a six-point block with an opposing checker on the bar,
and a draw at 200 turns. [Japan Backgammon League rules][sugoroku-rules]

[sugoroku-v1]: https://buildplay.fun/games/e249642e-d42b-4658-b433-34a3d07073ed/versions/1
[sugoroku-rules]: https://backgammon.or.jp/wp-content/uploads/2024/03/Bansugoroku_web_JBL.pdf#page=3

### Sugoroku v3

Export [pinned v2][sugoroku-v2] as `ui.js`, `presentation.json`, and
`translations.json` using the same split as the v2 repair. Apply
[sugoroku-v2.patch](sugoroku-v2.patch) with `patch -p1`.
The board identifies a multiplayer timeout when the platform ends play
before the rules report an outcome.

[sugoroku-v2]: https://buildplay.fun/games/e249642e-d42b-4658-b433-34a3d07073ed/versions/2

### Heroscape v2

Export the [pinned v1 package][heroscape-v1]. Write the complete declarative
UI and the seven authored translations to `presentation.json` and
`translations.json` as sorted two-space UTF-8 JSON. Write the English
interface instructions to `ui_instructions.txt`. End each file with one
newline and apply [heroscape-v1.patch](heroscape-v1.patch) with `patch -p1`.
The authored package is [heroscape.json](../declarative/heroscape.json).

Players tap a unit and see its legal moves on the board. The board shows
whose turn it is, each army's remaining strength, the latest action, and
the result. BuildPlay uses deterministic combat on a 5×4 square grid,
four units per army, and an ending by elimination or after 30 actions.
[Renegade's tabletop guide][heroscape-guide] and the [Annihilation
scenario][heroscape-annihilation] document the tabletop version.

[heroscape-v1]: https://buildplay.fun/games/6e9dceb3-a2d2-4774-a482-a79d5916255b/versions/1
[heroscape-guide]: https://heroscape.renegadegamestudios.com/pages.php?pageid=19054
[heroscape-annihilation]: https://renegadegamestudios.com/content/File%20Storage%20for%20site/Heroscape/Heroscape_SKU2_Scenario-Book_Print2_v2_WEB.pdf#page=12

### Gul Bara v3

Export [pinned v2][gul-bara-v2]. Write the rules engine and presentation reducer
to `server.js` and `ui.js`, and the English interface instructions to
`ui_instructions.txt`. Save the rest of `declarative_ui`, the seven authored
translations, and the approved examples with their schemas as
`presentation.json`, `translations.json`, and `unit_tests.json`.
Use sorted two-space UTF-8 JSON, LF endings and one trailing newline per file.
Apply [gul-bara-v2.patch](gul-bara-v2.patch) with `patch -p1`. The authored
package is [gul_bara.json](../declarative/gul_bara.json).

The board identifies the current player, separates legal checkers from
destinations, labels the bear-off tray, and shows remaining dice, upcoming
doubles, the last move, and the result. The rules use the maximum playable dice
in a doubles group and allow an immediate final bear-off when another die
remains. BuildPlay keeps two players with fifteen checkers each, same-direction
movement, single-checker blocks, the opening runner restriction, and cascades
from each player's fourth turn. A blocked group ends that turn.
[Novel Games rules][gul-bara-novel] · [Backgammon Galore rules][gul-bara-galore]

[gul-bara-v2]: https://buildplay.fun/games/94efc481-08f8-4e35-82f8-b6a499849c04/versions/2
[gul-bara-novel]: https://www.novelgames.com/en/mpgulbara/
[gul-bara-galore]: https://www.bkgm.com/variants/GulBara.html

### Gul Bara v4

Export the UI reducer from [pinned v3][gul-bara-v3] as `ui.js` and the rest
of `declarative_ui` as `presentation.json`. Use sorted two-space UTF-8 JSON,
LF endings and one trailing newline per file. Apply
[gul-bara-v3.patch](gul-bara-v3.patch) with `patch -p1`.

The home labels sit on solid dark panels, the point numbers are light over
the colored triangles, and the direction arrows are dark over the tan board.

[gul-bara-v3]: https://buildplay.fun/games/94efc481-08f8-4e35-82f8-b6a499849c04/versions/3

### Card Foundry v3

Export the server rules, presentation reducer and English interface
instructions from the [pinned v2 package][card-foundry-v2] as `server.js`,
`ui.js` and `ui_instructions.txt`. Save the remainder of the declarative UI,
the seven authored translations, the visibility flag and the approved
examples with schemas from the original authored package as
`presentation.json`, `translations.json`, `all_state_public.json` and
`unit_tests.json`. Use sorted two-space UTF-8 JSON and one trailing newline
per file. Apply [card-foundry-v2.patch](card-foundry-v2.patch) with
`patch -p1`. The current authored package is [card_foundry.json](../declarative/card_foundry.json).

Edit the suggested name and pick a named power. The table identifies the
active player, highlights playable cards, previews their point gains, and
shows the shared bank, last play and final scores. Computer players consider
the available point gains. The open table advances directly in pass-and-play.
BuildPlay keeps three or four seats, one forged card per player, reusable
shared cards, three fixed powers, and 16 total actions. [Riff Conner’s
rules][card-foundry-conner] document the free-form game that inspired it.

[card-foundry-v2]: https://buildplay.fun/games/1b234916-bafd-4a3d-9622-211cc199a403/versions/2
[card-foundry-conner]: https://www.math.stonybrook.edu/~gaston/barbelith/bwcards.pdf

### Katro v2

Export the rules engine, scene reducer and interface instructions from
[pinned v1][katro-v1] as `server.js`, `ui.js` and `ui_instructions.txt`.
Save the remainder of the declarative UI, authored translations and
approved examples with schemas from the v1 source package as
`presentation.json`, `translations.json` and `unit_tests.json`. Use sorted
two-space UTF-8 JSON and one trailing newline per file. Apply
[katro-v1.patch](katro-v1.patch) with `patch -p1`. The authored package is
[katro.json](../declarative/katro.json).

Pit hit areas are centered on the pits. The board names the active player,
marks the last drop, reports captures and shows the reason for finishing
along with both final seed counts. BuildPlay uses the same four-row
sowing track, two-pit captures and 360-turn limit. [De Voogt's field
report][katro-de-voogt] documents Malagasy Katra and Katro variants.

[katro-v1]: https://buildplay.fun/games/aa219e54-8108-40df-ad57-e3a99d337ec4/versions/1
[katro-de-voogt]: https://www.researchgate.net/publication/239522959_Distribution_of_mancala_board_games_a_methodological_inquiry

### Katro v3

Export the scene reducer and interface instructions from [pinned v2][katro-v2]
as `ui.js` and `ui_instructions.txt`. Save the remaining declarative UI and the
seven authored translations as `presentation.json` and `translations.json`,
using sorted two-space UTF-8 JSON with one trailing newline per file. Apply
[katro-v2.patch](katro-v2.patch) with `patch -p1`.

Each gold pit is a tap control with the seed count on the same element. Other
pits and the blue last-drop marker are inert. This removes the separate
target under the pit artwork that the Portal could mistake for a piece
selection.

[katro-v2]: https://buildplay.fun/games/aa219e54-8108-40df-ad57-e3a99d337ec4/versions/2

### 221B Baker Street v2

Export the [pinned v1 game][baker-street-v1]. Write the rules engine,
presentation reducer and English interface instructions to `server.js`,
`ui.js` and `ui_instructions.txt`. Save the remaining declarative UI,
the seven authored translations and the original authored examples as
`presentation.json`, `translations.json` and `unit_tests.json`.
Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply
[baker-street-v1.patch](baker-street-v1.patch) with `patch -p1`. The
authored package is [baker_street.json](../declarative/baker_street.json).

The board shows legal routes, the active investigator, shared clues, and
the latest move or strike. Accusations name each choice and can be reviewed
and revised before submission. The result shows the solution and how the
game ended, including platform timeouts. BuildPlay uses 2–4 players,
adjacent moves, shared clues, three strikes and a 60-move limit.
[Gibsons' edition][baker-street-gibsons] and its
[how-to-play video][baker-street-video] describe the tabletop deduction race.

[baker-street-v1]: https://buildplay.fun/games/a140bd3a-e699-4454-bc52-f58570a6c525/versions/1
[baker-street-gibsons]: https://gibsonsgames.co.uk/products/221b-baker-street
[baker-street-video]: https://www.youtube.com/watch?v=Od1n3IbAmSs

### 221B Baker Street v3

Export the reducer from [pinned v2][baker-street-v2] to `ui.js` and apply
[baker-street-v2.patch](baker-street-v2.patch) with `patch -p1`.
On-board labels shorten long display names and include the seat number
so players can identify turns and results on the fitted board.

[baker-street-v2]: https://buildplay.fun/games/a140bd3a-e699-4454-bc52-f58570a6c525/versions/2
### Fury of Dracula v2

Export the presentation reducer from [pinned v1][fury-dracula-v1] as
`ui.js` and the rest of `declarative_ui` as `presentation.json`. Export
the English interface instructions as `ui_instructions.txt`, the tutorial
as `tutorial.json` with `text` and `html`, and the seven authored locales as
`translations.json` (omit the generated English locale). Use sorted two-space
UTF-8 JSON and one trailing newline per file. Apply
[fury-of-dracula-v1.patch](fury-of-dracula-v1.patch) with `patch -p1`.
The authored package is [fury_of_dracula.json](../declarative/fury_of_dracula.json).

The map and action buttons identify legal travel and staying in place. The
round and active player stay visible alongside the numbered public trail.
Hunters and spectators see searches and trail clues. The board distinguishes
capture, survival, timeout, and early termination. The BuildPlay variant
keeps 2–4 seats, ten cities, a three-entry public trail and a 12-round
survival limit. [WizKids' fourth-edition overview][fury-dracula-wizkids] and
the [published Rules Reference][fury-dracula-reference] describe the
tabletop game's combat and influence rules.

[fury-dracula-v1]: https://buildplay.fun/games/c10ee62f-095a-479b-896b-9e6cd3e1b333/versions/1
[fury-dracula-wizkids]: https://wizkids.com/2019/01/02/hunt-the-worlds-most-notorious-vampire-in-fury-of-dracula-4th-edition-available-now/
[fury-dracula-reference]: https://assets.nmds.co.uk/furyofdracula/development/1.0.0/documents/rules-reference.pdf

### Gong Zhu v3

Export the server code, UI reducer, English rules and interface instructions
from [pinned v2][gong-zhu-v2] as `server.js`, `ui.js`, `rules.txt` and
`ui_instructions.txt`. Save the rest of the presentation, seven authored
translations, tutorial and approved examples with schemas as
`presentation.json`, `translations.json`, `tutorial.json` and `unit_tests.json`.
Use sorted two-space UTF-8 JSON, LF line endings and one trailing newline
per file. Apply [gong-zhu-v2.patch](gong-zhu-v2.patch) with `patch -p1`.

The table highlights playable cards, names the active seat, shows the current
trick alongside the previous winner and cards, and keeps that last trick
through a new deal. The scores show each seat's total and last deal's change.
The server reports the winner or draw, including in free matches. The rules
describe the existing four-seat, four-deal variant with rotating opening
leads, no exposure or trumps, and lowest penalty total winning. The
[Pagat rules][gong-zhu-pagat] explain the traditional version and variants.

[gong-zhu-v2]: https://buildplay.fun/games/847c6738-cc21-4459-8adc-67297ff8cc4f/versions/2
[gong-zhu-pagat]: https://www.pagat.com/reverse/gongzhu.html

### Patrol chess v2

Export the [pinned v1 game][patrol-chess-v1] and use the original approved
examples from `games/declarative/patrol_chess.json`. Write the rules engine,
presentation reducer and English interface instructions to `server.js`,
`ui.js` and `ui_instructions.txt`. Save the rest of the declarative UI,
the seven authored translations, and the approved examples and schemas as
`presentation.json`, `translations.json` and `unit_tests.json`.
Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply
[patrol-chess-v1.patch](patrol-chess-v1.patch) with `patch -p1`.
The authored package is [patrol_chess.json](../declarative/patrol_chess.json).

The board names the side to move, marks playable pieces and legal
destinations, and shows whether the selected piece is guarded. It marks
check and the last move, names promotion pieces, and explains the result.
Repetition counts en passant rights only when a legal capture is available.
The two-player BuildPlay variant retains standard chess movement and the
Patrol restriction on capture and check, along with automatic repetition,
fifty-move, bare-kings and 160-turn draws. The federation documents the
[Patrol restriction]. The [FIDE Laws of Chess] define the en passant
exception for repetition.

[patrol-chess-v1]: https://buildplay.fun/games/5973b9f7-68c1-49f0-aaca-6800992ab856/versions/1
[Patrol restriction]: https://www.wfcc.ch/wp-content/uploads/Agenda-Batumi-WCCC-2023.pdf#page=37
[FIDE Laws of Chess]: https://handbook.fide.com/chapter/E012023

### Gong Zhu v4

Export the scene reducer from [pinned v3][gong-zhu-v3] as `ui.js` with
LF line endings and one trailing newline. Apply
[gong-zhu-v3.patch](gong-zhu-v3.patch) with `patch -p1`.
Trick headings and seat captions clear the card artwork, and score changes
sit inside their seat panels.

[gong-zhu-v3]: https://buildplay.fun/games/847c6738-cc21-4459-8adc-67297ff8cc4f/versions/3

### Chinchón v2

Export the [pinned v1 game][chinchon-v1] and use the approved examples from
the original `games/declarative/chinchon.json`. Write the server rules,
reducer and English interface instructions to `server.js`, `ui.js` and
`ui_instructions.txt`. Save the rest of the presentation, seven authored
translations, and examples with schemas as `presentation.json`,
`translations.json` and `unit_tests.json`. Use sorted two-space UTF-8 JSON
and end each file with a newline. Apply [chinchon-v1.patch](chinchon-v1.patch)
with `patch -p1`.

Players tap either highlighted draw pile, then select a card to discard or
close. Gold dots identify closing discards. The result shows both players'
melds, unmatched cards and points, and any cards the defender laid off. The
scoring engine can extend a run repeatedly, as documented by
[Heraclio Fournier][chinchon-fournier] and the
[Club Conservador de Cartes i Jocs][chinchon-club]. The BuildPlay variant is
one deal for two players with a 40-card Spanish deck, a five-point closing
limit, a defender tie-break on nonzero closes, and an outright win for a
seven-card Chinchón.

[chinchon-v1]: https://buildplay.fun/games/37e94b59-e53e-43dd-9aa5-1b85a7d88fee/versions/1
[chinchon-fournier]: https://www.nhfournier.es/como-jugar/chinchon/
[chinchon-club]: https://www.cccj.es/reglaments/chinchon.htm

### Chinchón v3

Export the reducer from [pinned v2][chinchon-v2] as `ui.js` and apply
[chinchon-v2.patch](chinchon-v2.patch) with `patch -p1`. The gold closing
marker sits above the card face so it remains visible without covering the
card's tap area.

[chinchon-v2]: https://buildplay.fun/games/37e94b59-e53e-43dd-9aa5-1b85a7d88fee/versions/2

### The Godfather: Corleone's Empire v2

Export the [pinned v1 game][godfather-v1] as `server.js`, `ui.js`,
`rules.txt` and `ui_instructions.txt`. Keep the original line endings and
final newlines in the JavaScript. Save the rest of the declarative UI and
the seven authored locales as `presentation.json` and `translations.json`.
Save the v1 approved examples from the authored package as `unit_tests.json`.
Use sorted two-space UTF-8 JSON and one trailing newline for the JSON files
and the rules and instructions. Apply [the v1 repair
patch](the-godfather-corleones-empire-v1.patch) with `patch -p1` and set
`all_state_public` to `true`. The complete source is
[the game package](../declarative/the_godfather_corleones_empire.json).

BuildPlay uses six regions, dice attacks and eight rounds for 2–4 players.
Map routes show adjacency, gold regions show available actions, and the board
names the active seat and reports the latest action and combat totals. The
rules describe the existing outcomes for both winning and losing attacks.
The [CMON rulebook][godfather-cmon] documents the tabletop game's four-Act
worker-placement rules.

[godfather-v1]: https://buildplay.fun/games/9550f664-5fe8-48c3-b584-719ce9c9540d/versions/1
[godfather-cmon]: https://cmon-files.s3.amazonaws.com/pdf/assets_item/resource/65/GDF001-Rulebook.pdf

### Treblecross v2

Export the [pinned v1 game][treblecross-v1] as `server.js`, `ui.js`,
`rules.txt` and `ui_instructions.txt`. Keep the original JavaScript line
endings and final newlines. Save the other declarative UI fields, seven
authored locales, and tutorial text and HTML as `presentation.json`,
`translations.json` and `tutorial.json`. Save the original approved
examples with schemas as `unit_tests.json`. Use sorted two-space UTF-8
JSON with a trailing newline and end both text files with a newline. Apply
[treblecross-v1.patch](treblecross-v1.patch) with `patch -p1`. The
[complete game package](../declarative/treblecross.json) includes these changes.

The two-player game uses the shared X and first completed run of three
described in [Winning Ways][treblecross-winning-ways]. BuildPlay folds its
20-cell strip into four connected rows. The board names the active player,
highlights legal cells, marks the last placement, and traces the winning
run across bends. The rules and tutorial explain shared marks and
consecutive cells throughout the strip.

[treblecross-v1]: https://buildplay.fun/games/47221f15-f8ec-42c3-97da-8980626cac97/versions/1
[treblecross-winning-ways]: https://bobson.ludost.net/copycrime/Winning%20Ways%202nd%20Edition/Winning.Ways.for.Your.Mathematical.Plays.V1--1568811306.pdf#page=114

### Treblecross v3

Export the reducer from [pinned v2][treblecross-v2] as `ui.js` and apply
[treblecross-v2.patch](treblecross-v2.patch) with `patch -p1`. Board tiles,
marks, and the latest-move outline are passive. Only legal placements
expose tap and keyboard actions.

[treblecross-v2]: https://buildplay.fun/games/47221f15-f8ec-42c3-97da-8980626cac97/versions/2

### Cinch v2

Export the [pinned v1 game][cinch-v1] reducer as `ui.js` with its original
line endings. Save the other declarative UI fields as `presentation.json`
with top-level keys sorted. Save the seven authored locales as
`translations.json` in the original authoring order and the UI instructions
as `ui_instructions.txt`. Use two-space UTF-8 JSON and a final newline for
both JSON files and the instructions. Apply [cinch-v1.patch](cinch-v1.patch)
with `patch -p1`. The maintained source is [the complete game package](../declarative/cinch.json).

The table shows trump and the Left Pedro, legal cards, the last trick
winner, and each partnership’s score and deal points. Dealer filler
selection supports paging and keeps selections across pages. The result
shows the winning partners and the last deal’s score changes. The rules
retain the [American 62-point Double Pedro profile][cinch-pagat] with the
[stock-shortage agreement][cinch-guru].

[cinch-v1]: https://buildplay.fun/games/55fed9ee-54dc-4572-b87d-9fc388a6dcbb/versions/1
[cinch-pagat]: https://www.pagat.com/allfours/pedro.html
[cinch-guru]: https://guruofcards.com/en/games/cinch/

### Macau v2

Export the [pinned v1 game][macau-v1] rules and reducer as `server.js` and
`ui.js` with their original line endings. Save `description.txt`,
`rules.txt` and `ui_instructions.txt` with a trailing newline. Save the
other declarative UI fields as `presentation.json` with its top-level keys
sorted. Save the seven authored locales and tutorial as `translations.json`
and `tutorial.json`, and the v1 approved examples and schemas from the
authored package as `unit_tests.json`. Use two-space UTF-8 JSON with one
trailing newline, retaining the authored key order except in the presentation
file. Apply [macau-v1.patch](macau-v1.patch) with `patch -p1`. The maintained
source is [the game package](../declarative/macau.json).

The five-card BuildPlay variant uses suit and rank matching, wild aces, and
cross-stacking 2s and 3s as documented in [LITE Games' Macau rules][macau-lite].
BuildPlay deals one hand for 2–4 players, allows voluntary draws that end the
turn, and compares hand counts at the 200-turn limit. A ten can open the
discard pile as an ordinary card. The table identifies the current player,
the last play or draw, and the current suit or draw penalty. Larger card
targets and a dedicated ace suit choice support narrow screens.

[macau-v1]: https://buildplay.fun/games/37cd9e7e-6b01-4d03-986c-5aa7844095f3/versions/1
[macau-lite]: https://litegames.freshdesk.com/en/support/solutions/articles/60000701373-crazy-eights-rules-macau

### Fünfzehnern v2

Export the [pinned v1 game][funfzehnern-v1] rules and reducer as
`server.js` and `ui.js` with their original line endings. Save the
description, rules, and UI instructions as `description.txt`, `rules.txt`,
and `ui_instructions.txt`. Save the remaining declarative UI fields as
`presentation.json` with sorted top-level keys. Save the original authored
tutorial, seven translations, and approved examples and schemas as
`tutorial.json`, `translations.json`, and `unit_tests.json`. Use two-space
UTF-8 JSON and trailing newlines for these files. Apply
[funfzehnern-v1.patch](funfzehnern-v1.patch) with `patch -p1`. The maintained
source is [the complete game package](../declarative/funfzehnern.json).

BuildPlay's four-player variant deals two packets of four per player and
compares captured points after eight tricks. The lead is unrestricted and
the trick winner leads again, including across the redeal. See the
[Denexa rules][funfzehnern-denexa] for the traditional eight-card hand,
restricted leading, Zwang and scoring against fifteen. The repair shuffles
with the platform's match seed and shows the completed trick, who took it,
what it scored, the current turn and legal cards.

[funfzehnern-v1]: https://buildplay.fun/games/2a3a12a0-d0ec-42a3-90c8-3cec09464cdd/versions/1
[funfzehnern-denexa]: https://www.denexa.com/blog/funfzehnern-fifteens/

### Racetrack v2

Export [pinned v1][racetrack-v1]. Write its rules engine and reducer to
`server.js` and `ui.js`, and its English interface instructions to
`ui_instructions.txt`. Save the remaining declarative UI as
`presentation.json` and use the authored translations and approved examples
from the [v1 source package][racetrack-v1-source] for `translations.json` and
`unit_tests.json`. Use sorted two-space UTF-8 JSON and one trailing newline
in every file. Apply [racetrack-v1.patch](racetrack-v1.patch) with `patch -p1`.
The maintained package is [racetrack.json](../declarative/racetrack.json).

Check the whole driving segment against the road, stopping the check at the
finish line. The board identifies the current driver, legal landings, both
velocity components, the last move and the reason the race ended. BuildPlay
keeps its fixed 37-column course, shared squares, forward and sideways
velocity caps, recovery move and 120-turn distance fallback.
[Gardner’s original column][racetrack-gardner] · [FUN 2016 rules][racetrack-fun]

[racetrack-v1]: https://buildplay.fun/games/5667a0bf-ceaf-4d31-9bba-e39437b207dd/versions/1
[racetrack-v1-source]: https://github.com/yoav-zibin/course/blob/c0c3a591a7b10f4f0794d5273e7223d1b95593a6/games/declarative/racetrack.json
[racetrack-gardner]: https://www.scientificamerican.com/article/mathematical-games-1973-01/
[racetrack-fun]: https://doi.org/10.4230/LIPIcs.FUN.2016.6

### Racetrack v3

Export `declarative_ui.ui_code` from the
[pinned v2 game](https://buildplay.fun/games/5667a0bf-ceaf-4d31-9bba-e39437b207dd/versions/2)
as `ui.js` and apply [racetrack-v2.patch](racetrack-v2.patch) with `patch -p1`.
The car artwork, overview markers and landing rings are passive so taps
on the rings reach the legal destination controls. Each hit area is centered
on its ring.

### Gothic chess v3

Export the [pinned v1 game][gothic-chess-v1] server and reducer as
`server.js` and `ui.js`, keeping their original line endings. Save the English
rules as `rules.txt` and the remaining declarative UI fields as
`presentation.json` with sorted top-level keys. Use the original Gothic chess
package for `tutorial.json`, `translations.json`, and `unit_tests.json`.
Use two-space UTF-8 JSON with trailing newlines and apply
[gothic-chess-v1.patch](gothic-chess-v1.patch) with `patch -p1`.

The [maintained package](../declarative/gothic_chess.json) keeps Trice’s 10×8
setup, the chancellor and archbishop, six promotion choices, symmetric
three-square castling, and BuildPlay’s 160-move draw limit. The board marks
movable pieces, destinations, captures, check, and the last move. It names
checkmate, each board draw, and a match timeout. Repetition counts positions
with the same legal en passant rights. The game draws when only the kings or
the kings plus a single bishop or knight remain. See [Trice’s patent][gothic-chess-patent] and the
[Green Chess rules][gothic-chess-green].

[gothic-chess-v1]: https://buildplay.fun/games/e83fa756-4183-493e-996b-bac0b5302fe2/versions/1
[gothic-chess-patent]: https://patentimages.storage.googleapis.com/b6/57/df/b38bda9e434608/US6481716.pdf
[gothic-chess-green]: https://greenchess.net/rules.php?v=gothic

### Ghost v2

Export [pinned v1][ghost-v1] as `server.js`, `ui.js` and
`ui_instructions.txt`. Save the rest of the declarative UI and the seven
authored translations as `presentation.json` and `translations.json` in
sorted, two-space UTF-8 JSON. Give each file one trailing newline. Apply
[ghost-v1.patch](ghost-v1.patch) with `patch -p1`. The
[Ghost package](../declarative/ghost.json) includes the result. Rebuild its
presentation with `python3 tools/build_archived_deduction.py ghost`.

Ghost keeps two to six players, an English dictionary, automatic round
losses for completing words of four or more letters, challenges to resolve
bluffs, rotating round starters, and elimination at five losses. The
board highlights the newest letter and keeps the last round result visible
as play resumes. Once the fragment reaches the existing 200-letter
limit, the next player must challenge.
[UC Berkeley GamesCrafters][ghost-berkeley] documents the prefix and
completed-word rules. [Stanford's Ghost notes][ghost-stanford] describe
how challenges resolve bluffs.

[ghost-v1]: https://buildplay.fun/games/1327b91b-4d8d-4b16-9648-4b399fb60da8/versions/1
[ghost-berkeley]: https://gamescrafters.berkeley.edu/games/puzzles/software.php?game=ghost
[ghost-stanford]: https://web.stanford.edu/class/cs64/0928.pdf#page=40

### Thread & Tale v3

Export the server and reducer from [pinned v2][thread-tale-v2] to
`server.js` and `ui.js`. Save the remaining presentation and seven
authored translations to `presentation.json` and `translations.json`.
Use the original package's approved examples and schemas as
`unit_tests.json` and its English interface instructions as
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and a final newline.
Apply [thread-and-tale-v2.patch](thread-and-tale-v2.patch) with `patch -p1`.
The authored rules, reducer and translations live in
[the mobile rewrites](../mobile_rewrites). Regenerate
[the game package](../declarative/thread_and_tale.json) with
`python games/mobile_rewrites/build.py thread_and_tale` in the configured
Python environment.

BuildPlay's two- to four-player relay wins when the team passes all six
icons, and loses when repeats spend all three threads. The compact board
shows the next storyteller, the prompt, the cost of repeating an icon and
the latest complete line. The game retains every accepted line, and
computer storytellers supply a line inspired by the prompt.
[Atlas Games' rules][thread-tale-atlas] document the historical title alias.
[Zygomatic's Epic Stories][thread-tale-epic] uses a related picture-prompt relay.

[thread-tale-v2]: https://buildplay.fun/games/96ef7b10-924f-4b78-a512-1f450bfdfa04/versions/2
[thread-tale-atlas]: https://www.atlas-games.com/pdf_storage/OUAT3RulesWEB.pdf
[thread-tale-epic]: https://cdn.svc.asmodee.net/production-zygomatic/uploads/2025/04/ASMRSC02EN_ACTIONS_RULES_2024.pdf#page=2

### Tsoro Yematatu v2

Export the reducer from [pinned v1][tsoro-yematatu-v1] as `ui.js`, the
remaining declarative UI as `presentation.json`, the seven authored
translations as `translations.json`, and the English interface instructions
as `ui_instructions.txt`. Use sorted two-space UTF-8 JSON and one final newline
per file. Apply [tsoro-yematatu-v1.patch](tsoro-yematatu-v1.patch) with
`patch -p1`. The [maintained package](../declarative/tsoro_yematatu.json)
includes the result. Rebuild its presentation with
`python3 tools/build_archived_abstract_games.py tsoro_yematatu`.

The published variant uses the Zimbabwean seven-point triangle, first three in
a line, adjacent slides or straight jumps over either player's stone, and a
draw on the third occurrence with the same side to move. [InfoMap's game
sheet][tsoro-yematatu-infomap] describes the slide-and-jump variant.
[The Digital Ludeme Project][tsoro-yematatu-ludii] documents the historical
Zimbabwean triangle and an unrestricted move to the vacancy. The repair centers
the point hit areas, enables tap and drag movement, names the side to move and
marks the winning line or repetition draw.

[tsoro-yematatu-v1]: https://buildplay.fun/games/af9e3c51-4157-402f-908e-2d32c79fb1f1/versions/1
[tsoro-yematatu-infomap]: https://www.infomap.co.za/wp-content/uploads/2016/08/TSORO-A4.pdf
[tsoro-yematatu-ludii]: https://ludii.games/data.php?gameId=1390

### Modern Art (Open Auction) v2

Export the [pinned v1 game][modern-art-open-v1] rules engine and reducer as
`server.js` and `ui.js`. Save its English rules and interface instructions
as `rules.txt` and `ui_instructions.txt`. Save the remaining declarative UI
and seven authored locales as `presentation.json` and `translations.json`.
Use the original authored examples and schemas as `unit_tests.json`. Use sorted
two-space UTF-8 JSON and a trailing newline for these files. Apply
[modern-art-open-auction-v1.patch](modern-art-open-auction-v1.patch) with
`patch -p1`. The [maintained package](../declarative/modern_art_open_auction.json)
rebuilds its presentation with
`python3 tools/build_archived_auction_games.py modern_art_open_auction`.

The table identifies the seller, active bidder, highest bid, legal paintings,
the latest sale and the final result. Every painting has a matching tap target
even with a full second-round hand. An all-pass auction awards the painting to
the seller for free. BuildPlay keeps its 3–5 player, two-round, once-around
variant with the seller bidding last, raises of 1–8, and the third painting
by an artist ending the round. [CMON's rulebook][modern-art-cmon] describes the
underlying auction, payment, and artist valuation rules.

[modern-art-open-v1]: https://buildplay.fun/games/35499733-cba5-46a2-9357-ff040a455f37/versions/1
[modern-art-cmon]: https://www.cmon.com/wp-content/uploads/2023/06/MA_Rulebbok_Artbook_v18-low.pdf

### Modern Art (Open Auction) v3

Export `declarative_ui.ui_code` from [pinned v2][modern-art-open-v2] as
`ui.js` and apply [modern-art-open-auction-v2.patch](modern-art-open-auction-v2.patch)
with `patch -p1`. Painting artwork is passive so the portal routes taps to
the legal auction targets.

[modern-art-open-v2]: https://buildplay.fun/games/35499733-cba5-46a2-9357-ff040a455f37/versions/2

### Modern Art (Painting Auction) v2

Export [pinned v1][modern-art-painting-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `translations.json` without synthesized
English, and `ui-instructions.txt` from `game_ui_rules`. Export `unit-tests.json`
from the stored authoring examples and schemas. Use sorted two-space UTF-8
JSON and a trailing newline on each file. Apply
[modern-art-painting-auction-v1.patch](modern-art-painting-auction-v1.patch)
with `patch -p1 --fuzz=0`. The [standalone package](../declarative/modern_art_painting_auction.json)
contains the same candidate.

BuildPlay keeps its 3–4-player, two-round variant with public cash and preset
bids. Other seats get one bidding opportunity and the seller keeps the
painting free if everyone passes. As in the [CMON rulebook][modern-art-cmon],
the fifth painting counts for the artist's sale ranking and goes unsold.
Artists with no offers have no sale value. The table shows turns, legal
offers and bids, auction results, collections, sale prices, and the final
cash totals.

[modern-art-painting-v1]: https://buildplay.fun/games/b602a86d-9d90-45e8-bcbd-510b6eb642c7/versions/1

### Mouche v2

Export [pinned v1][mouche-v1] as `server.js`, `ui.js`, and
`ui_instructions.txt`. Save the remaining declarative UI and seven authored
translations as `presentation.json` and `translations.json`. Save the authored
examples and schemas as `unit_tests.json`. Use sorted two-space UTF-8 JSON and
one trailing newline per file. Apply [mouche-v1.patch](mouche-v1.patch) with
`patch -p1`. Rebuild the [maintained package](../declarative/mouche.json) with
`python3 tools/build_archived_trick_games.py mouche`.

The table distinguishes exchanging cards, keeping the original hand and passing
the deal. It names the turn and required play, shows each player's score and
recent trick, and preserves the fifth trick during the next exchange. BuildPlay
keeps its two-player, three-deal variant with Écarté ranking and automatic
mouche declarations. The [Académie des jeux][mouche-academie] documents the
historical flush comparison, and [Académie des Jeux Oubliés][mouche-salon]
describes the traditional exchange and trick rules.

[mouche-v1]: https://buildplay.fun/games/67c765e0-32f5-4b5c-a000-7a4cffc7ac79/versions/1
[mouche-academie]: https://upload.wikimedia.org/wikipedia/commons/a/a4/Acad%C3%A9mie_des_jeux-_contenant_les_principaux_jeux_de_cartes_et_de_combinaisons_%28IA_acadmiedesjeuxc00philgoog%29.pdf#page=108
[mouche-salon]: https://salondesjeux.fr/mouche.htm

### Ricochet Robots v2

Export [pinned v1][ricochet-robots-v1] as `server.js` and `ui.js`, the
remaining declarative UI as `presentation.json`, the seven authored locales
as `translations.json`, and the English rules and instructions as
`rules.txt` and `ui_instructions.txt`. Use the original authored examples
and schemas as `unit_tests.json`. Use sorted two-space UTF-8 JSON and one
final newline in each file. Apply [ricochet-robots-v1.patch](ricochet-robots-v1.patch)
with `patch -p1`. To regenerate the presentation of the
[maintained package](../declarative/ricochet_robots.json), run
`python3 tools/build_ricochet_robots.py`.

Failed attempts reset robot positions. Successful attempts carry positions
forward. The board marks legal stops, numbers the targets, identifies the
active player and reports the last action and the match result. The 2–4
player BuildPlay variant keeps the fixed 8×8 board, eight targets and eight
slides per attempt. [The publisher’s rules][ricochet-robots-rules] describe
sliding, target matching and resetting failed attempts.

[ricochet-robots-v1]: https://buildplay.fun/games/3be0e069-956d-4320-94fe-c78549a354da/versions/1
[ricochet-robots-rules]: https://www.riograndegames.com/wp-content/uploads/2013/02/RicochetRobots.pdf

### Breakthrough v2

From [pinned v1][breakthrough-v1], export the server as `server.js`,
the reducer as `ui.js`, the rest of the declarative package as
`presentation.json`, the seven authored translations as `translations.json`,
and the English interface instructions as `ui_instructions.txt`. Use the
original examples from the [maintained package's history][breakthrough-base]
for `unit_tests.json`. Format JSON with sorted keys, two-space indentation,
UTF-8 text and a final newline. Apply [breakthrough-v1.patch](breakthrough-v1.patch)
with `patch -p1`. To regenerate the [maintained package](../declarative/breakthrough.json)
presentation, run `python3 tools/build_archived_abstract_games.py breakthrough`.

The repair centers each tap area over its square, distinguishes moves from
captures, marks each side's goal rank and names the side to move. It carries the
latest accepted move through the view so the board can mark and animate its
path after a reload or in replay. The 8×8 setup and forward movement follow
[Dan Troyka's rules][breakthrough-rules] and the [2001 contest
publication][breakthrough-contest]. The BuildPlay win and draw adjudication
stays in place.

[breakthrough-v1]: https://buildplay.fun/games/2fb4ca69-25f2-4d3b-ba40-bdb0be28903d/versions/1
[breakthrough-base]: https://github.com/yoav-zibin/course/blob/cad14c1210d2c6943f52c6ce290ad4cca79f12e5/games/declarative/breakthrough.json
[breakthrough-rules]: https://superdupergames.org/rules/break.pdf
[breakthrough-contest]: https://www.abstractgames.org/uploads/1/1/6/4/116462923/abstract_games_issue_7.pdf#page=10

### Mouche v3

Export `declarative_ui.ui_code` from [pinned v2][mouche-v2] as `ui.js` and
apply [mouche-v2.patch](mouche-v2.patch) with `patch -p1`. Card art and highlights
are passive so taps reach the corresponding exchange and play targets.

[mouche-v2]: https://buildplay.fun/games/67c765e0-32f5-4b5c-a000-7a4cffc7ac79/versions/2

### Chopsticks v2

From [pinned v1][chopsticks-v1], export `server_code` as `server.js`,
`declarative_ui.ui_code` as `ui.js`, and the rest of `declarative_ui` as
`presentation.json`. Export the seven authored translations as
`translations.json` and the English interface instructions as
`ui_instructions.txt`. Use the existing examples from the
[original package][chopsticks-base] for `unit_tests.json`. Format JSON with
sorted keys, two-space indentation, UTF-8 and a final newline. Use one trailing
newline in each text file. Apply [chopsticks-v1.patch](chopsticks-v1.patch)
with `patch -p1`. Regenerate the maintained presentation with
`python3 tools/build_chopsticks.py`.

The repair makes hand artwork passive, centers the legal tap areas, and adds
turn, selection, split and attack feedback. The rules record the last accepted
action for spectators and replay. The BuildPlay variant retains the cutoff
at five, disables revivals and permits a split only between two live hands,
without swapping the counts. [Early Family Math][chopsticks-rules] documents
the cutoff and no-swap rules.

[chopsticks-v1]: https://buildplay.fun/games/63c89732-624a-40e8-a716-de4e091c21cf/versions/1
[chopsticks-base]: https://github.com/yoav-zibin/course/blob/64a3064e142b4cbd4ba6e9a82677de41583bf346/games/declarative/chopsticks.json
[chopsticks-rules]: https://earlyfamilymath.org/activities/chopsticks-hand-game/

### Chopsticks (Declarative) v2

Export the import package for [pinned v1][chopsticks-declarative-v1].
Write `server_code` as `server.js`, `declarative_ui.ui_code` as `ui.js`, and
the rest of `declarative_ui` as `presentation.json`. Export the seven
authored locales as `translations.json` and the existing `tutorial` and
`unit_tests` as JSON. Write the description, rules and interface instructions
to `description.txt`, `rules.txt` and `ui_instructions.txt`. Use sorted
two-space UTF-8 JSON and a final newline in every file. Apply
[chopsticks-declarative-v1.patch](chopsticks-declarative-v1.patch) with
`patch -p1 --fuzz=0` and restore the changed fields to the import package.

This listing uses the [shared Chopsticks board](../declarative/chopsticks_ui.js)
with its original `legalMoves` view. It highlights legal taps, previews
attacks and shows the last move and winner. The rules report a winner even
in zero-token matches. BuildPlay uses the cutoff at five with permanent
knockouts and splits between two live hands that change their distribution.
[Early Family Math][chopsticks-rules] documents the cutoff and no-swap rules.

[chopsticks-declarative-v1]: https://buildplay.fun/games/a16312bd-fc5f-4c76-b8cb-c59fd7744d98/versions/1

### Minichess v2

Export the [pinned v1 game][minichess-v1] to `server.js` and `ui.js`.
Save its remaining declarative UI as `presentation.json`, the seven authored
locales as `translations.json`, English rules as `rules.txt`, and the original
approved examples and schemas from the authored package as `unit_tests.json`.
Use sorted two-space UTF-8 JSON and one final newline per file. Apply
[minichess-v1.patch](minichess-v1.patch) with `patch -p1`. The maintained files
are [the authored package](../declarative/minichess.json) and
[the reducer source](../declarative/minichess_ui.js).

The Gardner opening places like pieces on the same files. Pawns advance one
square and the variant omits castling and en passant. The board centers the
tap zones, marks legal sources and destinations, identifies check and recent
moves, and explains each rules-generated ending. BuildPlay treats its threefold
repetition and fifty-move draws as automatic.
[Gardner study][minichess-study] · [FIDE laws][minichess-fide]

[minichess-v1]: https://buildplay.fun/games/0566c500-7ac6-46ac-8d94-d4e80e19f3e7/versions/1
[minichess-study]: https://arxiv.org/abs/1307.7118
[minichess-fide]: https://handbook.fide.com/chapter/e012023

### Sleeping Queens v2

Export the [pinned v1 game][sleeping-queens-v1] rules engine and reducer as
`server.js` and `ui.js`. Save the remaining declarative UI as
`presentation.json` and the English interface instructions as
`ui_instructions.txt`. Use the original authored examples and seven locales
for `unit_tests.json` and `translations.json`. Format JSON with sorted keys,
two-space indentation and UTF-8 text. Use one final newline in each file.
Apply [sleeping-queens-v1.patch](sleeping-queens-v1.patch) with `patch -p1`.
Regenerate the [maintained package](../declarative/sleeping_queens.json) with
`python3 tools/build_archived_collection_cards.py sleeping_queens`.

The compact table shows the turn, legal cards, queen points at stake, the
previous play and the final result. Either matching number card can select
the pair. The latest play is saved in the filtered game view. BuildPlay
retains its 2–4 player variant with eight queens, a four-queen or 40-point
win, automatic defense, and scoring when the draw pile is exhausted.
[Gamewright's rules][sleeping-queens-rules] describe the tabletop game.

[sleeping-queens-v1]: https://buildplay.fun/games/99cdd028-e7ce-4f0d-88a2-365dc58f0689/versions/1
[sleeping-queens-rules]: https://gamewright.com/pdfs/Rules/SleepingQueensTM-RULES.pdf

### Commands & Colors: Ancients v2

Export the [pinned v1 game][ancients-v1] to `server.js`, `ui.js`,
`presentation.json`, and `translations.json`. Separate the reducer from
the presentation and omit the synthesized English translation. Use sorted,
two-space UTF-8 JSON and one trailing newline per file. Apply
[commands-and-colors-ancients-v1.patch](commands-and-colors-ancients-v1.patch)
with `patch -p1`. The maintained authoring files are
[the game package](../declarative/commands_and_colors_ancients.json) and
[the reducer](../declarative/commands_and_colors_ancients_ui.js).

The board identifies the army, phase, legal sources, legal destinations and
battle results. Leadership choices require an eligible leader in the chosen
section. The card still offers its one-unit option. A mounted order presents
one fallback when the army has neither mounted units nor leaders. BuildPlay
uses the two-player Akragas scenario with Syracuse opening and victory at
five banners. [GMT rulebook][ancients-rules] · [GMT scenario book][ancients-scenario]

[ancients-v1]: https://buildplay.fun/games/484e286d-a6d9-4e1e-8fa4-c178559feb8c/versions/1
[ancients-rules]: https://gmtwebsiteassets.s3.us-west-2.amazonaws.com/living_rules/CC_Rules_2009.pdf
[ancients-scenario]: https://www.gmtgames.com/living_rules/CC%20Scenario2ndEd-201.pdf#page=2

### YINSH v5

Export the [pinned v4 game][yinsh-v4] rules and reducer to `server.js` and
`ui.js`. Save the remaining presentation, seven authored translations and
approved example contract as `presentation.json`, `translations.json` and
`unit_tests.json`. Use sorted two-space UTF-8 JSON with a final newline.
Save the English interface instructions as `ui_instructions.txt`. Apply
[yinsh-v4.patch](yinsh-v4.patch) with `patch -p1`.

The board shows legal rings and landings, previews scoring slides and ring
removals, and records the last move and result. Row detection now finds a
qualifying run even when a shorter group precedes it on the same axis.
BuildPlay uses its fixed 61-point setup, full runs of five or more of the
moving side's markers, and a 150-move or blocked-position score comparison.
See the [GIPF Project rules][yinsh-gipf] and [Rio Grande rulebook][yinsh-rio]
for the physical edition.

[yinsh-v4]: https://buildplay.fun/games/8343f669-f3bd-4c02-a3e9-cbd86d8da2ec/versions/4
[yinsh-gipf]: https://www.gipf.com/yinsh/rules/rules.html
[yinsh-rio]: https://www.riograndegames.com/wp-content/uploads/2013/02/Yinsh-Rules.pdf

### Bridg-It v2

Export the reducer from [pinned v1][bridg-it-v1] to `ui.js` and the
English interface instructions to `ui_instructions.txt`. Use
`presentation.json` for the presentation without `ui_code` and
`translations.json` for the seven authored locales. Use sorted two-space
UTF-8 JSON and a trailing newline in each export. Apply
[bridg-it-v1.patch](bridg-it-v1.patch) with `patch -p1`. The source package
is [bridg_it.json](../declarative/bridg_it.json).

Centered markers show legal bridges, and the header shows each side’s goal
and the player to act. Gold marks the last bridge and outlines the winning
chain. BuildPlay uses Gale’s placement rules on the commercial board geometry
with Red first, Blue second, and an unlimited supply of permanent bridges.
See [Gardner’s account][bridg-it-gardner] and
[the Gathering 4 Gardner rules card][bridg-it-g4g].

[bridg-it-v1]: https://buildplay.fun/games/332bffa4-e6a0-446e-b5a9-484e969c2d10/versions/1
[bridg-it-gardner]: https://bobson.ludost.net/copycrime/mgardner/gardner03.pdf#page=212
[bridg-it-g4g]: https://www.gathering4gardner.org/wp-content/uploads/2021/03/CardDeckOfGames-English.pdf#page=17

### Mystery Date v2

Export the [pinned v1 game][mystery-date-v1] to `server.js`, `ui.js`,
`presentation.json`, `translations.json`, `unit_tests.json`, and
`ui_instructions.txt`. Remove `ui_code` from the presentation export and
omit the synthesized English translation. Use sorted two-space UTF-8 JSON
with a trailing newline. Use the v1 authoring package for the approved
examples. Apply [mystery-date-v1.patch](mystery-date-v1.patch) with
`patch -p1`. The maintained sources are
[the game package](../declarative/mystery_date.json) and
[the reducer](../declarative/mystery_date_ui.js).

The board names the four dates, counts the player's sets, and explains
draws, duds, door guesses, and the deck-exhaustion result. Only the drawer
sees the identity of a drawn date card. BuildPlay uses a 2–4 player card
variant with one fixed mystery date, four kinds of date cards, and duds in
the deck. The [1965 Classic Edition rulebook][mystery-date-rules] documents
the original four dates and the matching-set objective.

[mystery-date-v1]: https://buildplay.fun/games/72b4ee31-7f7a-44a9-8537-304ec046b0de/versions/1
[mystery-date-rules]: https://winning-moves.com/images/MysteryDate_rules.pdf

### Mystery Date v3

Export `ui_code` from [pinned v2][mystery-date-v2] to `ui.js` and apply
[mystery-date-v2.patch](mystery-date-v2.patch) with `patch -p1`. The set
markers are explicitly passive so keyboard, touch, and assistive technology
offer the turn's game actions without decorative selection targets.

[mystery-date-v2]: https://buildplay.fun/games/72b4ee31-7f7a-44a9-8537-304ec046b0de/versions/2

### Bagh-Chal v2

Export [pinned v1][bagh-chal-v1] to `server.js`, `ui.js`, and
`ui_instructions.txt`. Save the remaining declarative UI as
`presentation.json`, the seven authored locales as `translations.json`,
and the approved examples from the [original package][bagh-chal-original]
as `unit_tests.json`. Use sorted two-space UTF-8 JSON and a trailing newline
in each file. Apply [bagh-chal-v1.patch](bagh-chal-v1.patch) with `patch -p1`.
The maintained package is [bagh_chal.json](../declarative/bagh_chal.json).

Legal taps are centered on the intersections. The board shows the side to
play, goat counts, legal sources, steps and jumps, the last move and the
result. The engine records each accepted placement, step or capture so the
board can show it during play and replay.

Goats place first, then slide after twenty placements. Tigers start in the
corners and may step or jump one goat along a drawn line. Five captures win
for the tigers, and trapping all four tigers wins for the goats. BuildPlay's
variant draws when goats cannot move or after 200 plies without a winner.
See the [Lemery Games rulebook][bagh-chal-lemery] and
[Baghchaal's rules][bagh-chal-nepal] for the board, phases and capture rules.

### Bagh-Chal v3

Apply [bagh-chal-v2.patch](bagh-chal-v2.patch) to the reducer from
[pinned v2][bagh-chal-v2]. Board pieces are passive so the legal targets
receive taps through the visible pieces.

[bagh-chal-v1]: https://buildplay.fun/games/018018d2-edd6-49ef-84b1-9c6cc7b6f535/versions/1
[bagh-chal-v2]: https://buildplay.fun/games/018018d2-edd6-49ef-84b1-9c6cc7b6f535/versions/2
[bagh-chal-original]: https://github.com/yoav-zibin/course/blob/0a9c63ce3eaade1a98b20b8499b57210efa44d60/games/declarative/bagh_chal.json
[bagh-chal-lemery]: https://c.tabletopia.com/games/bagh-chal-the-ancient-game-of-nepal/rules/bagh-chal-rulebook/en
[bagh-chal-nepal]: https://www.baghchaal.com/rules/

### German Whist v2

Export the rules and reducer from [pinned v1][german-whist-v1] to
`server.js` and `ui.js`. Save the presentation without `ui_code`, the
seven authored translations, the [original approved examples][german-whist-source],
and the English interface instructions as `presentation.json`,
`translations.json`, `unit_tests.json`, and `ui_instructions.txt`.
Use sorted two-space UTF-8 JSON and a final newline in each export.
Apply [german-whist-v1.patch](german-whist-v1.patch) with `patch -p1`.
The maintained sources are [the package](../declarative/german_whist.json)
and [the reducer](../declarative/german_whist_ui.js).

The opening deal uses the platform's match-specific shuffle. The table
shows trump, the current phase and leader, playable cards, the public
draw prize, the last trick and its winner, and the scoring-stage totals.
The two-player variant requires following suit in both stages and plays
all 26 tricks. Only the last 13 count. See [Pagat][german-whist-pagat]
and [Card Commons][german-whist-commons].

[german-whist-v1]: https://buildplay.fun/games/0a2bb36a-2929-406c-abd2-fbd5cde744d2/versions/1
[german-whist-source]: https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/german_whist.json
[german-whist-pagat]: https://www.pagat.com/whist/german_whist.html
[german-whist-commons]: https://play.jamesdamore.com/german-whist/rules/

### German Whist v3

Export the reducer from [pinned v2][german-whist-v2] to `ui.js` and apply
[german-whist-v2.patch](german-whist-v2.patch) with `patch -p1`. The card
artwork is passive so taps go to the highlighted card's centered target.

[german-whist-v2]: https://buildplay.fun/games/0a2bb36a-2929-406c-abd2-fbd5cde744d2/versions/2

### Brass: Lancashire v2

Export the [pinned v1 package][brass-lancashire-v1] rules and reducer as
`server.js` and `ui.js`. Save the remaining presentation and seven authored
translations as `presentation.json` and `translations.json`. Use the approved
examples from the [original package][brass-lancashire-original] as
`unit_tests.json`. Use sorted two-space UTF-8 JSON and one trailing newline per
file, then apply [brass-lancashire-v1.patch](brass-lancashire-v1.patch) with
`patch -p1`. The maintained package is
[brass_lancashire.json](../declarative/brass_lancashire.json).

The board shows the active player, round, affordable links, numbered town
slots, industry costs, income, and the final standings. Each accepted action
is recorded for turn feedback and history review. BuildPlay uses a simplified
one-action, twelve-round variant for two to four players. Roxley's published
edition uses cards, changing turn order, and separate Canal and Rail eras.
[Roxley rulebook][brass-lancashire-roxley]

[brass-lancashire-v1]: https://buildplay.fun/games/b571b00f-7352-4764-9310-f0e3bb6ca81b/versions/1
[brass-lancashire-original]: https://github.com/yoav-zibin/course/blob/d896d1d/games/declarative/brass_lancashire.json
[brass-lancashire-roxley]: https://roxley.com/products/brass-lancashire

### Brass: Lancashire v3

Export the [pinned v2 reducer][brass-lancashire-v2] as `ui.js` and apply
[brass-lancashire-v2.patch](brass-lancashire-v2.patch) with `patch -p1`.
Decorative town, link, and industry pieces now leave taps to the legal targets.

[brass-lancashire-v2]: https://buildplay.fun/games/b571b00f-7352-4764-9310-f0e3bb6ca81b/versions/2

### Bashni v2

Export the rules and reducer from [pinned v1][bashni-v1] as `server.js`
and `ui.js`. Save the remaining presentation, seven authored translations,
the [original approved examples][bashni-original], and interface instructions
as `presentation.json`, `translations.json`, `unit_tests.json`, and
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and a final newline
in each export, then apply [bashni-v1.patch](bashni-v1.patch) with `patch -p1`.
The maintained package is [bashni.json](../declarative/bashni.json).

Each tower displays the side and rank of its top piece. Outlines show legal
sources, gold marks compulsory captures, and the board previews each landing
before submitting the full capture. The board shows the last accepted path
during play and replay. Human capture paths are validated hop by hop so
routes that reach identical positions remain playable.

BuildPlay uses 8×8 Russian column draughts with flying kings, backward
captures, immediate promotion, and repeat jumps over a tower that still
has an opposing leader. No legal move loses. A game that reaches 200 plies
without a winner draws. See the [Desyatoe Korolevstvo rulebook][bashni-publisher]
for the tower mechanics and [FreeBoardGames][bashni-freeboardgames] for
movement and captures.

[bashni-v1]: https://buildplay.fun/games/a4a18476-a2ee-412c-aabc-4696705a7c77/versions/1
[bashni-original]: https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/bashni.json
[bashni-publisher]: https://cdn21vek.by/img/galleries/8552/977/5004920_desjatoe_korolevstvo_65f330faa5781.pdf#page=3
[bashni-freeboardgames]: https://www.freeboardgames.org/en/play/bashni

### Brandeln v2

Export [pinned v1][brandeln-v1] as `server.js`, `ui.js`, and
`presentation.json` without `ui_code`. Export the seven authored locales as
`translations.json` and the [original approved examples and schemas][brandeln-original]
as `unit_tests.json`. Use sorted two-space UTF-8 JSON and a final newline for
each JSON export. Apply [brandeln-v1.patch](brandeln-v1.patch) with `patch -p1`.
The maintained sources are [the package](../declarative/brandeln.json) and
[the reducer](../declarative/brandeln_ui.js).

The compact table explains each bid's trick target, names the soloist and
trump, and shows the last trick and its winner. Legal cards have centered
tap targets and passive artwork. At the finish the table names the winning
side and keeps the final scores and trick visible.

BuildPlay uses four seats, one seven-trick deal, five contracts, compulsory
following, trumping when void and beating the trick when possible. The top
trumps are jack and seven. A single bidding pass around the table and a
forced Brändl for the first seat after four passes are part of this variant.
See [Pierer][brandeln-pierer] and [ASS Altenburger][brandeln-ass] for the
historical bidding and card play and [HowTo.Cards][brandeln-variant] for
the five-contract variant.

[brandeln-v1]: https://buildplay.fun/games/318ea94f-de34-4d1c-bf51-fb3d72d6a1d5/versions/1
[brandeln-original]: https://github.com/yoav-zibin/course/blob/c8ca800b3aa5a8311e6dc2b96e27eb2ee822b8a6/games/declarative/brandeln.json
[brandeln-pierer]: https://pierer.de-academic.com/127692/Brandeln
[brandeln-ass]: https://www.spielkarten.com/wp-content/uploads/2019/07/22501345_365erSpielesammlung.pdf#page=36
[brandeln-variant]: https://howto.cards/de/brandeln/

### Three-Card Brag v2

Export the [pinned v1 package][three-card-brag-v1] reducer as `ui.js` and the
rest of `declarative_ui` as `presentation.json`. Export the seven authored
locales as `translations.json`, and save the logic rules and interface
instructions as `rules.txt` and `ui_instructions.txt`. Use sorted two-space
UTF-8 JSON and a final newline in each export. Apply
[three-card-brag-v1.patch](three-card-brag-v1.patch) with `patch -p1`.
The maintained sources are [the package](../declarative/three_card_brag.json)
and [the reducer](../declarative/three_card_brag_ui.js).

The compact table keeps the viewer's hand at the bottom, marks the active
seat, explains what Call and Fold do at each turn, and labels both hands
at a showdown. Fold results identify the winner and the player who folded.
The revised text describes the fixed pot and when it is set.

BuildPlay uses a single deal for two seats, a fixed pot, call or fold,
ace-high prials, and a split on equal hands. In traditional Brag, blind
play and raises are available, a prial of threes is highest, and a tie
at a paid showdown goes to the player who was seen.
[Pagat][three-card-brag-pagat] · [David Parlett][three-card-brag-parlett]

[three-card-brag-v1]: https://buildplay.fun/games/9f7bc1e7-25bf-4858-ac9e-040c7117f102/versions/1
[three-card-brag-pagat]: https://www.pagat.com/vying/brag.html
[three-card-brag-parlett]: https://rexresearch1.com/CardGamesLibrary/PenguinBookCardGames.pdf#page=784

### Domaine v2

Export [pinned v1][domaine-v1] as `ui.js`, `presentation.json` without
`ui_code`, `translations.json` with the seven authored locales, and
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and a final newline
for each export, then apply [domaine-v1.patch](domaine-v1.patch) with
`patch -p1`. The maintained [package](../declarative/domaine.json) embeds the
[reducer](../declarative/domaine_ui.js) after its card data and English strings.

Setup highlights legal castle squares, then the adjacent knight squares.
The map shows coordinate labels, territory owners, distinct mines, legal
border sites and the latest accepted action. Cards show their actions and
prices, including the forest surcharge in legal knight actions. The board
names the active player and keeps the scores and any ducat bonuses visible
at the end. The Mayfair/Kosmos 2003 rules and FAQ rulings govern the two- to
four-player implementation. Two-player games include the neutral faction.
[Rulebook][domaine-rules] and [CATAN FAQ][domaine-faq].

[domaine-v1]: https://buildplay.fun/games/668f5666-1edb-4796-a6f2-981ae43001dd/versions/1
[domaine-rules]: https://www.catan.com/sites/default/files/2021-08/domaine_rules.pdf
[domaine-faq]: https://www.catan.com/faq/domaine

### Set v2

Export [pinned v1][set-v1] as `server.js`, `ui.js` and `presentation.json`
without `ui_code`. Export the seven authored locales as `translations.json`,
the [original approved examples and schemas][set-original] as `unit_tests.json`,
and the published rules and interface instructions as `rules.txt` and
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and a final newline
in each file. Apply [set-game-v1.patch](set-game-v1.patch) with `patch -p1`.
The maintained [package](../declarative/set_game.json) embeds the
[reducer](../declarative/set_game_ui.js) after its English strings.

The four-column table uses open, striped and solid symbols and names those
attributes for assistive technology. Selection feedback identifies a feature
to recheck. The board marks the active seat, retains the last claimed trio
in the public view, and displays ties and final scores.

BuildPlay uses an 81-card deck, two to six players taking turns, automatic
dealing when no set exists, and one point per accepted set. It keeps its
diamond, circle and triangle symbols. The [PlayMonster rulebook][set-rules]
confirms the four-feature set test, 12-card deal and scoring. The tabletop
rules use simultaneous claims and a penalty for an incorrect claim.

[set-v1]: https://buildplay.fun/games/a7cd9ff0-f8d3-44d6-9f2b-1eea772486f2/versions/1
[set-original]: https://github.com/yoav-zibin/course/blob/808d9beee1029164ad5327883b4645b1d9a7c60d/games/declarative/set_game.json
[set-rules]: https://www.playmonster.com/wp-content/uploads/2020/01/SETRules.pdf

### Star v2

Export [pinned v1][star-v1] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `translations.json` with the seven authored locales, and
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and a final newline
for each export, then apply [star-v1.patch](star-v1.patch) with `patch -p1`.
Rebuild the [package](../declarative/star.json) with
`python3 tools/build_archived_positions.py star`.

The two-player 5×6 variant uses 75 playable hexes, 33 scoring cells, the
opening swap, and a full-board or two-pass finish. The compact board shows
the scoring perimeter, legal hexes, active colour, latest action and final
scores. The rules view offers the swap only on White’s opening reply.
[Silverman’s rules and board][star-rules] and [Kadon’s publication history][star-history].

[star-v1]: https://buildplay.fun/games/ea216726-5b23-4014-9a35-8d81e1a378ad/versions/1
[star-rules]: https://drericsilverman.com/2020/02/22/connection-games-ii-y-poly-y-star-and-star/#star
[star-history]: https://www.gamepuzzles.com/starbook-final.pdf#page=19

### Tapp Tarock v2

Export the [pinned v1 game][tapp-tarock-v1] reducer as `ui.js` and the
rest of `declarative_ui` as `presentation.json`. Export the seven authored
locales as `translations.json` and the published rules and interface
instructions as `rules.txt` and `ui_instructions.txt`. Use sorted two-space
UTF-8 JSON and a trailing newline for each export. Apply
[tapp-tarock-v1.patch](tapp-tarock-v1.patch) with `patch -p1`. The maintained
[package](../declarative/tapp_tarock.json) embeds the
[reducer](../declarative/tapp_tarock_ui.js) after the English strings.

The compact table names the active seat, shows both talon halves, counts
selected discards and highlights legal cards. It keeps the last trick
winner visible and shows the soloist's card points, payments and session
standings during settlement. It preserves the three-player, three-deal
Parlett/Babsch profile with a 54-card deck, four bids, a free choice of
talon half in exchange contracts, and separate Pagat scoring.
[Parlett's rules][tapp-tarock-parlett] · [Piatnik's card guide][tapp-tarock-piatnik]

[tapp-tarock-v1]: https://buildplay.fun/games/e419284e-5b78-4f2c-87f6-51c755fca209/versions/1
[tapp-tarock-parlett]: https://rexresearch1.com/CardGamesLibrary/PenguinBookCardGames.pdf#page=512
[tapp-tarock-piatnik]: https://www.piatnik.com/ueber-uns/magazin/die-abwechslungsreichen-spielvarianten-des-tarock

### Escoba v2

Export the [pinned v1 package][escoba-v1] reducer as `ui.js` and the remaining
declarative UI as `presentation.json`. Export the seven authored locales as
`translations.json` and the interface instructions as `ui_instructions.txt`.
Use sorted two-space UTF-8 JSON and a final newline for each export. Apply
[escoba-v1.patch](escoba-v1.patch) with `patch -p1`. The maintained sources are
[the package](../declarative/escoba.json) and [the reducer](../declarative/escoba_ui.js).

The compact table exposes card taps directly and shows the selected total
against 15. It reports a play, opening sweep, or escoba and displays both
players' scoring breakdown at the end of the deck. Early endings without a
score show that the match ended.

BuildPlay uses a two-player single-deck variant with a fixed dealer, a required
capture when the chosen card can make 15, and one point each for majorities
in cards, coins and sevens, the seven of coins, and each escoba.
[Fournier][escoba-fournier] · [Pagat][escoba-pagat]

[escoba-v1]: https://buildplay.fun/games/c9ba57fe-37cb-40a1-b2a4-075e76b452c4/versions/1
[escoba-fournier]: https://www.nhfournier.es/como-jugar/escoba/
[escoba-pagat]: https://www.pagat.com/es/fishing/escoba.html

### Last Floe v3

Export the [pinned v2 package][last-floe-v2] as `ui.js`,
`presentation.json` (without `ui_code`), and `translations.json` (the seven
authored locales). Use sorted two-space UTF-8 JSON and a final newline in
each export. Apply [last-floe-v2.patch](last-floe-v2.patch) with `patch -p1`.
The maintained [package](../declarative/last_floe.json) embeds the
[reducer](../declarative/last_floe_ui.js).

The board projects the rules engine's axial coordinates so legal slides
appear straight. Legal ice is directly tappable, the selected penguin shows
how many fish the starting floe yields, and the four numbered seats and fish
totals fit in two rows. The result distinguishes a win, a draw and an early
ending.

BuildPlay's four-seat variant uses two penguins per player, skips blocked
seats, tallies fish under stranded penguins at the end and draws on equal
highest fish totals. The publisher rules also describe other seat counts and
break equal fish totals by collected floes.
[Fantasy Flight Games][last-floe-ffg] · [Next Move Games][last-floe-nextmove]

[last-floe-v2]: https://buildplay.fun/games/c9e1c2ad-5329-4460-b570-b8e9bd49ab37/versions/2
[last-floe-ffg]: https://images-cdn.fantasyflightgames.com/ffg_content/hey-thats-my-fish-board-game/hey-thats-my-fish-rulebook.pdf
[last-floe-nextmove]: https://cdn.svc.asmodee.net/production-nextmove/uploads/2024/05/EN-HTMF-Rulebook-lowres.pdf

### Achi v2

Export [pinned v1](https://buildplay.fun/games/e5f761c4-1ab9-4fd8-8dd7-4ca8dded6170/versions/1)
as `ui.js`, `presentation.json` and `translations.json`. Exclude `ui_code`
from the presentation and the synthesized English locale from translations.
Format JSON with sorted keys, two-space indentation, UTF-8 text and a final
newline. Apply [achi-v1.patch](achi-v1.patch) using `patch -p1`. Rebuild the
[authored package](../declarative/achi.json) from the
[reducer](../declarative/achi_ui.js) with
`python3 tools/build_archived_abstract_games.py achi`.

The [Children’s Museum Houston rules](https://www.cmhouston.org/games/achi)
and [MIND Research Institute rules](https://cdn2.hubspot.net/hubfs/237516/MIND%20Research%20Institute/MathMINDs/Printables/printable-fmn-achi.pdf#page=1)
describe four pieces per player, wins by three in a row in either phase, and
slides to adjacent empty points along the lines. BuildPlay also ends the match
when the next player is blocked or the 40-slide limit is reached. The board
shows each turn and phase, legal placements and slides, and the finish.

### Mississippi Stud v3

Use the [pinned v2 version][mississippi-stud-v2] and its authoring package.
Export the server and reducer as `server.js` and `ui.js` with LF endings.
Export the presentation without `ui_code` and `assets` as `presentation.json`,
the seven authored translations as `translations.json`, the unit-test artifact
as `examples.json`, and the `rules`, `ui_instructions` and `tutorial` fields as
`text.json`. Use sorted, two-space UTF-8 JSON and final newlines. Apply
[the v2 repair](mississippi-stud-v2.patch) with `patch -p1`, then reassemble
the package with the original card assets. The maintained sources are the
[package](../declarative/mississippi_stud.json),
[rules](../declarative/mississippi_stud_rules.js), and
[reducer](../declarative/mississippi_stud_ui.js).

The table shows the betting street, total wager, recent action, privately
resolved hand, chip changes, and final winner or tie. The rules stop revealing
community cards when everyone has folded. Standard street wagers and hand
rankings come from the [Massachusetts Gaming Commission rules][mississippi-mgc]
and [Ocean Casino paytable][mississippi-ocean]. BuildPlay uses two to six
seats, five hands, 200 starting chips, a five-chip ante, no side bets,
and the same 100× profit for a royal flush and any other straight flush.

[mississippi-stud-v2]: https://buildplay.fun/games/24f8a2b4-7bcc-497a-a54d-331b1564e234/versions/2
[mississippi-mgc]: https://massgaming.com/wp-content/uploads/Rules-Mississippi-Stud-10-08-2020.pdf#page=7
[mississippi-ocean]: https://www.theoceanac.com/casino/table-games/how-to-play-mississippi-stud

### Tonk v2

Export [pinned v1][tonk-v1] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `translations.json` without the synthesized English
entry, `rules.txt`, and `ui_instructions.txt`. Use sorted, two-space UTF-8
JSON and one trailing newline per file. Apply [tonk-v1.patch](tonk-v1.patch)
with `patch -p1`. Rebuild the [maintained package](../declarative/tonk.json)
from the [rules](../declarative/tonk_rules.js) and
[reducer](../declarative/tonk_ui.js) with
`python3 tools/build_archived_meld_actions.py tonk`.

The two-player table shows tappable draw piles, the selected cards, whose
turn it is, and the latest play. At an opening tonk or the end of the hand
it shows both hands and any points used to decide the result. Discarding
the last card now wins the hand immediately. The five-card deal, opening
49/50 rule, spreads and going out by discarding follow [Pagat’s account of
Tonk][tonk-pagat]. BuildPlay opts for 50 over 49, hits on your own spreads,
a knock after the draw with a strict deadwood comparison, and a showdown
after two final turns. [Bicycle’s Tunk][tonk-bicycle] describes a separate
seven-card variant.

[tonk-v1]: https://buildplay.fun/games/f01a6e81-e626-47f7-984f-42902dbebe46/versions/1
[tonk-pagat]: https://www.pagat.com/rummy/tonk.html
[tonk-bicycle]: https://bicyclecards.com/how-to-play/tunk/

### Shogun v2

Export the [pinned v1 authoring package][shogun-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `translations.json` with the seven
authored locales, `unit_tests.json`, `rules.txt` and `ui_instructions.txt`.
Write JSON with sorted keys, two-space indentation and UTF-8 text.
Preserve the server source's internal line endings and end each export with
one newline. Apply [shogun-v1.patch](shogun-v1.patch) with `patch -p1`.
The [authored package](../declarative/shogun.json) embeds the
[reducer](../declarative/shogun_ui.js) preceded by its English string table.

The map draws the authoritative links between regions, highlights available
deployments and attacks, and records battle totals and territory changes.
The rules explain the existing two- to four-player BuildPlay variant,
including eight turns each, defender-favored combat ties, and scoring from
stars and units. Dirk Henn’s tabletop rules use action planning and a battle
tower. [Queen Games rulebook][shogun-queen]

[shogun-v1]: https://buildplay.fun/games/de7cd21e-907b-4bec-8124-8c31ff32ae42/versions/1
[shogun-queen]: https://rules.queen-games.com/shogun_en.pdf

### Tiddlywinks v2

Export the [pinned v1 authoring package][tiddlywinks-v1] as `server.js`,
`ui.js`, `presentation.json` without `ui_code`, `translations.json` with
the seven authored locales, `unit_tests.json`, `rules.txt` and
`ui_instructions.txt`. Use sorted, two-space UTF-8 JSON with a final newline.
Apply [tiddlywinks-v1.patch](tiddlywinks-v1.patch) with `patch -p1`.
Rebuild the [maintained package](../declarative/tiddlywinks.json) from the
[rules](../declarative/tiddlywinks_rules.js) and
[reducer](../declarative/tiddlywinks_ui.js) with
`python3 tools/build_tiddlywinks.py`.

The [IFTwA rules][tiddlywinks-iftwa] describe potting and squopping, where
covering a wink makes it unavailable. BuildPlay uses two seats, four winks
each, a 7×7 grid, exact one- to four-cell shots, automatic skips for a
fully covered player, and a 120-shot limit. The first seat starts and
potting does not grant another shot. The board names the acting player,
marks legal sources and landing squares, supports tap and drag after
selection, and shows the last accepted shot and the finish.

[tiddlywinks-v1]: https://buildplay.fun/games/0d3d122f-4fca-4db7-bf43-4f2acbb74735/versions/1
[tiddlywinks-iftwa]: https://www.iftwa.org/the-official-rules-of-tiddlywinks/

### Take It Easy v2

Export the reducer from [pinned v1][take-it-easy-v1] as `ui.js`, the
declarative package without the reducer as `presentation.json`, and the seven
authored locales as `translations.json`. Use sorted two-space UTF-8 JSON
and one final newline for the JSON exports. Apply
[take-it-easy-v1.patch](take-it-easy-v1.patch) with `patch -p1`. The maintained
package is [Take It Easy](../declarative/take_it_easy.json).

BuildPlay's explicitly documented 2–4 player drafting version scores nine
numbered items and awards five bonus points for owning all three of a color.
The board groups items by color and symbol, distinguishes legal picks from
claimed items, and shows the active seat, the latest pick, set bonuses and
the final result. The [Burley Games edition][take-it-easy-publisher] and
[Ravensburger rulebook][take-it-easy-rules] describe the original parallel
19-hex placement game.

[take-it-easy-v1]: https://buildplay.fun/games/bae5dd85-d038-40d8-a189-b9565ee500e2/versions/1
[take-it-easy-publisher]: https://www.burleygames.com/product-page/copy-of-take-it-easy-the-european-edition
[take-it-easy-rules]: https://www.ggnf.de/spielanleitungen/takeiteasy/takeiteasy.pdf#page=1

### Dark Souls: The Board Game v2

Export the [pinned v1 package][dark-souls-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `translations.json` without the
synthesized English entry, `unit_tests.json`, `rules.txt` and
`ui_instructions.txt`. Use sorted keys, two-space indentation and UTF-8 for JSON.
Preserve the server source's internal line endings and finish each file with
one newline. Apply [dark_souls_the_board_game-v1.patch](dark_souls_the_board_game-v1.patch)
with `patch -p1`. The [maintained package](../declarative/dark_souls_the_board_game.json)
embeds the [reducer](../declarative/dark_souls_the_board_game_ui.js) with its English strings.

BuildPlay's two- or three-player encounter uses a shared health pool, round-based
enemy strikes, and a progress goal. The board shows the acting player, legal
actions, resources, the last action and its immediate consequences, and the
team result. Lethal strikes stop health at zero. Attack odds, shield and repair
values, and the ten-round limit come from the published BuildPlay variant. The
publisher's tabletop rules cover individual characters, alternating
activations and a campaign. [Steamforged core rulebook][dark-souls-rulebook]

[dark-souls-v1]: https://buildplay.fun/games/19b40101-6402-4513-b65f-3679ba652f07/versions/1
[dark-souls-rulebook]: https://cdn.1j1ju.com/medias/dc/56/ec-dark-souls-the-board-game-rulebook.pdf

### Frontier Rails v2

Export [pinned v1](https://buildplay.fun/games/83d08532-86cb-4010-ba7b-17e2173ced2d/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` containing the seven authored locales, and
`ui_instructions.txt`. Use sorted, two-space UTF-8 JSON and one trailing
newline per file. Apply [frontier-rails-v1.patch](frontier-rails-v1.patch)
with `patch -p1`. Rebuild the maintained package with
`python3 tools/build_frontier_rails.py`.

The [TransAmerica rulebook](https://www.riograndegames.com/wp-content/uploads/2013/02/TransAmerica-Rules.pdf)
describes the five secret destinations, shared network and track costs.
Frontier Rails uses its original map, immediate round endings, and
nearest-city-first penalties. The repair follows actual shortest-path
predecessors when scoring and restores numbered destinations, usable
track highlights, turn status and the round results.

### Kille — Värmland Five-Card Game v2

Export [pinned v1](https://buildplay.fun/games/bb3bc4fd-494a-475a-b766-97cb1af475af/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
containing the seven authored locales. Use sorted, two-space UTF-8 JSON
and one trailing newline per file. Apply
[kille_varmland-v1.patch](kille_varmland-v1.patch) with `patch -p1`.
The [maintained package](../declarative/kille_varmland.json) embeds the
[reducer](../declarative/kille_varmland_ui.js) with its English strings.

The table shows Kille ranks on the cards, the available exchange and lead
actions, four public tricks with their winners, and the final cards and
penalties. The rules engine keeps the five-card Värmland variant with up to
three exchanges, forced follows, a lowest-card declaration, and elimination
at 50 points. [Joachim Parrow's rules](https://user.it.uu.se/~joachim/kille.html) ·
[Lyckans Talisman](https://kortspel.lyckans-talisman.se/Spelbeskrivningar/Krypkille%20%28Varmland%29.pdf)

### Crossroads Journal v3

Export the [pinned v2 presentation](https://buildplay.fun/games/0bdcd009-1a3f-4c3d-a962-eb1e57b5f8e3/versions/2)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Use sorted, two-space UTF-8 JSON and one trailing
newline. Apply [crossroads-journal-v2.patch](crossroads-journal-v2.patch) with
`patch -p1`. The [maintained package](../declarative/crossroads_journal.json)
embeds the [reducer](../mobile_rewrites/crossroads_journal_ui.js). Rebuild with
`python3 games/mobile_rewrites/build.py crossroads_journal`.

Crossroads Journal uses a seven-stop loop for 2–4 players. Players write an
entry and travel one or two stops. A new journal symbol gives two points, or a
repeated symbol gives one point on that stop’s second shared visit. The highest
score after 15 entries wins. The board identifies the current group stop and the
legal destinations, and shows the acting player, latest entry, scores and
result. The [Fall of Magic publisher rules](https://heartofthedeernicorn.com/wp-content/uploads/2016/01/instructions-EN.pdf)
describe the original collaborative scroll journey.

### Bulls and Cows Duel v2

Export the [pinned v1 authoring package](https://buildplay.fun/games/c52c2cde-d637-4156-a02d-30fc2af6b0e5/versions/1).
Save `declarative_ui.ui_code` as `ui.js`. Save the rest of `declarative_ui`,
the seven authored translations, and the tutorial as `presentation.json`,
`translations.json`, and `tutorial.json` in sorted, two-space UTF-8 JSON.
Save `rules` and `ui_instructions` as `rules.txt` and `ui_instructions.txt`.
End each file with a newline and apply
[bulls_and_cows_duel-v1.patch](bulls_and_cows_duel-v1.patch)
with `patch -p1`. The standalone [source package](../declarative/bulls_and_cows_duel.json)
includes the same changes.

The keypad offers unused digits and enables submission after four distinct
digits. The board names the active player, keeps secret codes hidden until
revealed by their owner or a completed duel, and puts the newest guess first
with separate bull and cow counts. A platform-ended match has a separate
status. Each duelist sets their own code and has ten guesses. Leading zero is
legal, and four bulls win immediately. See the
[two-player rules](https://www.bullsandcowsgame.com/printable-grid.pdf#page=1)
and the [ACM contest rules](https://codeforces.com/gym/101411/attachments/download/5632/20092010-acmicpc-neerc-western-subregional-contest-en.pdf#page=2).

### Khet v2

Export the [pinned v1 package](https://buildplay.fun/games/47cc7da1-583f-439f-acb6-38d78e0bb070/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui_instructions.txt`. Use sorted, two-space UTF-8 JSON
and one trailing newline per file. Apply [khet-v1.patch](khet-v1.patch) with
`patch -p1`. Rebuild the [maintained package](../declarative/khet.json) with
`python3 tools/build_archived_chess_family.py khet`.

BuildPlay uses the two-player Khet 2.0 Classic opening, automatic firing, the
marked-square rule for both pieces in a swap, and a 400-turn draw cap. The
board shows the actual mirror planes, the current player, legal destinations
and rotations, and the latest shot and result. [Innovention Toys rulebook](https://www.jeux-abstraits.fr/wp-content/uploads/2026/01/The_Laser_Game_-_Khet_2.0_Instructions.pdf)

### Mensch ärgere Dich nicht v2

Export [pinned v1][mensch-v1] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `rules.txt`, `ui_instructions.txt`, and
`translations.json` without synthesized English. Take `unit_tests.json`
from the [original authored package][mensch-original]. Use sorted two-space
UTF-8 JSON, LF endings, and one trailing newline per file. Apply
[mensch_argere_dich_nicht-v1.patch](mensch_argere_dich_nicht-v1.patch) with
`patch -p1`. The [maintained package](../declarative/mensch_argere_dich_nicht.json)
embeds the [board reducer](../declarative/mensch_argere_dich_nicht_ui.js).

BuildPlay uses a two-piece sprint for two to four players on a shared
18-square track. Both pieces start together, friendly pieces may share a
square, and any roll that reaches or passes 18 finishes a piece. Captures
send rivals back to Start, and a six earns another roll. [Schmidt Spiele's
rulebook][mensch-rules] describes the original four-piece game. The digital
board shows the die, the current player's legal moves, captures, each
player's finished pieces, and the winner.

[mensch-v1]: https://buildplay.fun/games/55c54db2-3baa-4da4-8879-3d065169571c/versions/1
[mensch-original]: https://github.com/yoav-zibin/course/blob/c7a5827363ab85ad26d929e333b6c0b5d4575ab5/games/declarative/mensch_argere_dich_nicht.json
[mensch-rules]: https://www.schmidtspiele.de/files/Produkte/5/51204%20-%20Mensch%20%C3%84rgere%20Dich%20nicht%C2%AE/51204_Maedn_DE.pdf

### Faro v2

Export [pinned v1][faro-v1] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `rules.txt`, `ui_instructions.txt`, and
`translations.json` without English. Take `unit_tests.json` from the
[original package][faro-original]. Write sorted two-space UTF-8 JSON and end
each file with a newline. Apply [faro-v1.patch](faro-v1.patch) with `patch -p1`.
Rebuild the [authored package](../declarative/faro.json) presentation with
`python3 tools/build_archived_card_tables.py faro`.

BuildPlay uses a 13-round rank-guessing variant for two to four players.
Everyone starts with 10 chips. One player bets on one card per round, then
gains or loses one chip. The table shows who acts, the count remaining for
each rank, the last bet and chip change, every revealed card and the result.
[The American Hoyle][faro-hoyle] documents historical two-card Banker and
Player turns, copper bets, splits and calling the final turn.

[faro-v1]: https://buildplay.fun/games/000b2730-cd05-44c0-932a-8be6ce28b907/versions/1
[faro-original]: https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/faro.json
[faro-hoyle]: https://upload.wikimedia.org/wikipedia/commons/b/bc/The_American_Hoyle%2C_or%2C_Gentleman%27s_hand-book_of_games_%28Brisbane%2C_1864%29_%28americanhoyleorg00dick%29.pdf#page=214

### Kharbaga v2

Export [pinned v1][kharbaga-v1] as `server.js`, `ui.js`, `presentation.json`
without `ui_code`, `ui_instructions.txt`, and `translations.json` without
synthesized English. Take `unit_tests.json` from the [original package][kharbaga-original].
Use sorted, two-space UTF-8 JSON and one trailing newline per file. Apply
[kharbaga-v1.patch](kharbaga-v1.patch) with `patch -p1`. Rebuild the
[maintained package](../declarative/kharbaga.json) presentation with
`python3 tools/build_archived_chess_family.py kharbaga`.

BuildPlay uses a 25-point lattice with 12 pieces per side, compulsory maximum
capture, and flying Mullahs. The board marks legal pieces and landings, keeps
the jumping piece selected during a chain, and shows the last action and
result. A man ending on the far rank is crowned even when its jump takes
the last opposing piece. [Digital Ludeme Project rules][kharbaga-rules]

[kharbaga-v1]: https://buildplay.fun/games/5b3924e8-8681-4ee1-9415-7510922416ea/versions/1
[kharbaga-original]: https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/kharbaga.json
[kharbaga-rules]: https://ludii.games/details.php?keyword=Kharbaga

### Klaberjass v2

Export [pinned v1][klaberjass-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `translations.json` without English,
`rules.txt`, and `ui_instructions.txt`. Use `unit_tests.json` from the
[original authored package][klaberjass-original]. Write sorted, two-space
UTF-8 JSON with a final newline. End each source and text file with a
single newline and apply [klaberjass-v1.patch](klaberjass-v1.patch) with
`patch -p1`. The [authored package](../declarative/klaberjass.json) contains
the merged result.

BuildPlay plays one nine-trick deal with a 32-card deck, both nine-card
hands dealt up front, compulsory trump choice after three passes, and a
defender win on tied points. [ASS Altenburger][klaberjass-altenburger]
and [Pagat][klaberjass-pagat] describe longer variants with declarations.
The table displays legal card actions, each bidding stage, current and previous
trick cards in play order, and points from the most recent trick including the
last-trick bonus. Computer players consider their hand when deciding
whether to accept the turned suit.

[klaberjass-v1]: https://buildplay.fun/games/bd5d1da1-8d83-40e2-8815-4ae9f7b8d7d9/versions/1
[klaberjass-original]: https://github.com/yoav-zibin/course/blob/0c338e7ed0dd80a0de9f1717e11ce80b43794dea/games/declarative/klaberjass.json
[klaberjass-altenburger]: https://www.spielkarten.com/wp-content/uploads/2019/07/22501345_365erSpielesammlung.pdf#page=50
[klaberjass-pagat]: https://www.pagat.com/jass/bela.html

### Tute v2

Export the [pinned v1 presentation][tute-v1] as `ui.js`, `presentation.json`
without `ui_code`, `ui_instructions.txt`, and `translations.json` without
synthesized English. Use sorted two-space UTF-8 JSON, LF endings, and one
trailing newline per file. Apply [tute-v1.patch](tute-v1.patch) with
`patch -p1`. Rebuild the [maintained package](../declarative/tute.json)
with `python3 tools/build_archived_trick_games.py tute`.

BuildPlay uses one two-player deal, with eight cards per seat, strict
following and overtaking throughout the deal, and an immediate win for
declaring tute. The table shows captured and declared points, the previous
trick alongside the current play, the actual trump exchange, and the deal
result. [Fournier][tute-fournier] and the [Club Conservador de Cartes i Jocs][tute-club]
describe related two-player variants with relaxed obligations during the draw.

[tute-v1]: https://buildplay.fun/games/e12f976e-d1db-44af-aa90-7e4323bda3b4/versions/1
[tute-fournier]: https://www.nhfournier.es/como-jugar/tute/
[tute-club]: https://www.cccj.es/reglaments/tute.htm

### Red Dog v2

Export [pinned v1][red-dog-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `rules.txt`, `ui_instructions.txt`,
and `translations.json` without English. Take `unit_tests.json` from the
[original package][red-dog-original]. Write sorted two-space UTF-8 JSON and
end each export with a single newline. Apply [red-dog-v1.patch](red-dog-v1.patch)
with `patch -p1`. Rebuild the [authored package](../declarative/red_dog.json)
presentation with `python3 tools/build_archived_card_tables.py red_dog`.

BuildPlay deals one independent hand to each of two to five players from a
single deck. Each player chooses one or two virtual chips after seeing their
end cards. The highest net score wins, with ties at the top. The
[Massachusetts rules][red-dog-mass] and [Washington rules][red-dog-wa]
confirm ace-high ranks, the strict spread, the pair payout and the consecutive
push. A consecutive push now leaves the next card in the deck. The table
shows the active seat, available wager, spread or pair odds, last wager and
chip change, and the result.

[red-dog-v1]: https://buildplay.fun/games/c7eff4c2-c47c-4fc7-93d8-7514cc17ecf3/versions/1
[red-dog-original]: https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/red_dog.json
[red-dog-mass]: https://massgaming.com/wp-content/uploads/Rules-Red-Dog-10-08-2020.pdf
[red-dog-wa]: https://wsgc.wa.gov/sites/default/files/2023-11/112_red-dog.pdf

### Nain Jaune v2

Export [pinned v1][nain-jaune-v1] as `ui.js`, `presentation.json` without
`ui_code`, `translations.json` without synthesized English, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON
and one trailing newline per file. Apply [nain-jaune-v1.patch](nain-jaune-v1.patch)
with `patch -p1`. Rebuild the [authored package](../declarative/nain_jaune.json)
from its [reducer](../declarative/nain_jaune_ui.js) with
`python3 tools/build_archived_table_sheets.py nain_jaune`.

BuildPlay uses a single deal for 3–8 players. Kings and a full circuit of
passes let the last player lead any rank. The five classic cards award
bonus counters automatically, and the first player to empty their hand wins.
The table shows the whole hand, legal plays, required passes, the last play
and any bonus it earned, and the final winner. [Djeco rulebook][nain-jaune-djeco]
· [PAPJ rules][nain-jaune-papj]

[nain-jaune-v1]: https://buildplay.fun/games/c7d87fcd-5f4c-40b1-b261-672c294da4f2/versions/1
[nain-jaune-djeco]: https://www.magasindejouets.fr/img/cms/regles/djeco/DJ05237-RDJ-FR-EN-DE-ES-IT-PT-NL-SV-DA-RU.pdf#page=5
[nain-jaune-papj]: https://www.papj.fr/contentpapj/uploads/2021/05/Regle-du-jeu-Le-nain-jaune.pdf

### Pandemic Legacy v2

Export the [pinned v1 package](https://buildplay.fun/games/84a60009-19fc-4305-999a-085be8b44152/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Take `unit_tests.json` from the
[original package](https://github.com/yoav-zibin/course/blob/fc1a6a117c1451d9ae926c2762abe4545b3a3747/games/declarative/pandemic_legacy.json).
Use sorted, two-space UTF-8 JSON and one trailing newline per export.
Apply [pandemic-legacy-v1.patch](pandemic-legacy-v1.patch) with `patch -p1`.
Rebuild the [authored package](../declarative/pandemic_legacy.json) presentation
with `python3 tools/build_pandemic_legacy.py`.

BuildPlay uses an eight-city standalone scenario for two to four players.
Each turn has two actions and curing a disease costs three cards of one
color at Atlanta. The [Z-Man Games Season 1 rules](https://www.zmangames.com/game/pandemic-legacy-season-1/)
describe the tabletop campaign and its practice scenario. The repair shows
legal routes, full hands grouped by city and disease, public action and
infection feedback, and the cause of defeat. Computer teammates return to
Atlanta when they have the cards for a cure.

### Los Alamos Chess v2

Export [pinned v1][los-alamos-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `translations.json` without
synthesized English, `flags.json` with `all_state_public`, and
`ui_instructions.txt` from `game_ui_rules`. Take `unit_tests.json` from the
[v1 source package][los-alamos-original]. Use sorted two-space UTF-8 JSON
and one final newline per file. Apply
[los-alamos-chess-v1.patch](los-alamos-chess-v1.patch) with `patch -p1`.
Rebuild the [authored presentation](../declarative/los_alamos_chess.json)
from its [reducer](../declarative/los_alamos_chess_ui.js) with
`python3 tools/build_archived_chess_family.py los_alamos_chess`.

The [ICGA Journal analysis][los-alamos-icga] describes the historical
six-by-six game with single-step pawns and queen, rook or knight promotion.
BuildPlay uses the same setup and movement alongside [FIDE draw rules][los-alamos-fide]
and a 300-half-move limit. The board identifies the active color and legal
moves, highlights check and the last move, and names the result. The opening
draw offer can be accepted on Black's first turn. Pass-and-play shows the
public board directly at each turn.

[los-alamos-v1]: https://buildplay.fun/games/2419ae10-9734-413a-b974-3da2f66acb2f/versions/1
[los-alamos-original]: https://github.com/yoav-zibin/course/blob/696fb33/games/declarative/los_alamos_chess.json
[los-alamos-icga]: https://journals.sagepub.com/doi/10.3233/ICG-240247
[los-alamos-fide]: https://handbook.fide.com/chapter/OnlineChessRegulations

### President (Round Series) v2

Export [pinned v1][president-rounds-v1] as `server.js`, `ui.js`,
`presentation.json` without `ui_code`, `rules.txt` and `ui_instructions.txt`
from the published rules fields, and `translations.json` without synthesized
English. Use sorted two-space UTF-8 JSON and one trailing newline per export.
Apply [president-round-series-v1.patch](president-round-series-v1.patch) with
`patch -p1`. Rebuild the [authored package](../declarative/president_rounds.json)
from its [reducer](../declarative/president_rounds_ui.js) with
`python3 tools/build_archived_shedding.py president_rounds`.

BuildPlay uses three to eight fixed seats, two jokers, equal-single skips,
bombs, and automatic exchanges in a three-round series. The repair assigns
the pile to the last player after a skip, resumes clockwise from the last
player if they went out, and lets computer players use a single two to clear
a multi-card pile. The move cap now allows the series to finish within the
platform’s 1,000-move recording limit. The board shows turn, score, card count, finish order,
pile feedback, and legal hand selections. [Bicycle][president-rounds-bicycle]
describes the base climbing game and [Pagat][president-rounds-pagat] documents
related opening, skip, bomb, and exchange variants.

[president-rounds-v1]: https://buildplay.fun/games/47b774f2-f033-4823-82d2-0983850be004/versions/1
[president-rounds-bicycle]: https://bicyclecards.com/how-to-play/presidents/
[president-rounds-pagat]: https://www.pagat.com/climbing/president.html

### Eleven Men's Morris v2

Export the [pinned v1 package](https://buildplay.fun/games/7d0592f2-7707-4911-9241-1dc7d895902c/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Use `unit_tests.json` from the
[original package](https://github.com/yoav-zibin/course/blob/a4d331b26390b4628ddaaf1498a54e170d08453b/games/declarative/eleven_mens_morris.json).
Write sorted two-space UTF-8 JSON and one final newline per file. Apply
[eleven-mens-morris-v1.patch](eleven-mens-morris-v1.patch) with `patch -p1`.
Rebuild the [authored presentation](../declarative/eleven_mens_morris.json)
with `python3 tools/build_archived_morris_games.py eleven_mens_morris`.

BuildPlay uses eleven pieces per side, a 24-point diagonal board, one
capture per mill and adjacent slides throughout. The new board centers
the tap areas and shows the active player, phase, reserves, pieces in play,
last action and result. A mill on move 400 can no longer start a 401st move.
[Novel Games](https://www.novelgames.com/en/elevenmensmorris/) documents
the eleven-piece game with flying. [Masters Traditional Games](https://www.mastersofgames.com/rules/morris-rules.htm)
documents the diagonal layout, optional flying and the usual win conditions.

### Lasker Morris v2

Export the [pinned v1 package](https://buildplay.fun/games/cd6c5be7-2959-4c2c-a0f4-c4bf0bc06931/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Take `unit_tests.json` from the
[original authoring package](https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/lasker_morris.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](lasker-morris-v1.patch) with `patch -p1 --fuzz=0`, then
restore `ui.js` to `declarative_ui.ui_code`. Rebuild the bundled
presentation with `python3 tools/build_archived_morris_games.py lasker_morris`.

Both players start with ten pieces, may place or slide from their first turn,
and can fly once down to three pieces with an empty reserve. BuildPlay allows
one capture even for a double mill, protects pieces in mills while any
opposing piece is outside a mill, and draws at 400 actions if nobody has won.
The board highlights legal placements, moves, and captures, shows the last
action and result, and stops at the limit even if action 400 forms a mill.
[Stahlhacke's study and translation of Lasker](https://althofer.de/stahlhacke-lasker-morris-2003.pdf#page=2) ·
[Morris manual](https://www.nine-mens-morris.net/manual.html)

### Quartets v2

Export [pinned v1](https://buildplay.fun/games/567dfdb9-ed60-4ec8-a04b-0987e4ada219/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`ui_instructions.txt`, and `translations.json` without synthesized English.
Use the four existing examples in the v1 import package for `unit_tests.json`.
Normalize JavaScript to LF and serialize JSON with sorted keys, two-space
indentation, and unescaped Unicode. End each export with one newline.
Apply [quartets-v1.patch](quartets-v1.patch) with `patch -p1`.
The [maintained package](../declarative/quartets.json) embeds the
[game reducer](../declarative/quartets_ui.js) after its source string table.

The 2–6 player BuildPlay variant follows the 52-card [Bicycle Go Fish rules](https://bicyclecards.com/how-to-play/go-fish/).
Players request every card of a rank they hold, draw from the stock on a miss,
and automatically set aside each completed quartet. The
[European Commission's Classic Quartet rules](https://regions-and-cities.ec.europa.eu/policy/communication/campaigns/card-game-rules_en)
describe the related specific-card, fully dealt variant. The table groups
the private hand by rank, identifies legal opponents by name, and shows the
stock, last request, public hand counts, collected ranks, and final standings.
The rules return an explicit win or draw independently of token payouts.

### Qin v2

Export [pinned v1](https://buildplay.fun/games/713d0884-c647-4285-bc02-2cf6e5af2fb7/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `rules.txt` and
`ui_instructions.txt` from the published text fields. Export `tutorial.json`
with `html` and `text` from the published tutorial. Take
`unit_tests.json` from the [original package](https://github.com/yoav-zibin/course/blob/55601fb8b9d1e564f6e1cd60f49e53351d088215/games/declarative/qin.json).
Use sorted two-space UTF-8 JSON with unescaped Unicode and one trailing
newline per export. Apply [qin-v1.patch](qin-v1.patch) with `patch -p1`.
Rebuild the [maintained package](../declarative/qin.json) from its
[reducer](../declarative/qin_ui.js) with
`python3 tools/build_archived_hand_games.py qin`.

BuildPlay uses a two-player, 12 × 10 Bird-style board, fixed White first,
24 pagodas per seat and scoring when the next seat is blocked. The
[R&R Games rulebook](https://rnrgames.com/Content/RRGames/images/ProductRules/QIN_Rules.pdf)
allows placements touching lone province spaces and protects existing
major provinces from absorption. The board identifies playable tiles,
legal orientations and locations, turn, reserves, territory, the last
placement, and the result.

### Oh Hell! v2

Export [pinned v1](https://buildplay.fun/games/14f4ea16-1c8e-4526-89cb-fdb7ae3d2e93/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Use sorted two-space UTF-8 JSON with unescaped Unicode
and a final newline on each file. Apply [oh-hell-v1.patch](oh-hell-v1.patch)
with `patch -p1`. Rebuild the [authored package](../declarative/oh_hell.json)
from its [reducer](../declarative/oh_hell_ui.js) with
`python3 tools/build_archived_trick_games.py oh_hell`.

BuildPlay plays a single seven-trick deal for three or four players. It uses
the last-bid restriction documented by [Pagat](https://www.pagat.com/exact/ohhell.html)
and the exact-bid scoring and trick rules described in
[Bicycle's Oh Pshaw rules](https://bicyclecards.com/how-to-play/oh-pshaw).
The table marks legal bids and cards, shows bids and tricks won by seat,
and reports the last trick winner and final scores. Computer players that
have hit their bid prefer a losing card when one is available.

### The Amazing Labyrinth v4

Export [pinned v3](https://buildplay.fun/games/9e9703ec-c229-4eaf-9516-ff98254a1dde/versions/3)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from
the other presentation fields, `ui_instructions.txt` from `game_ui_rules`,
and `translations.json` without synthesized English. Use sorted two-space
UTF-8 JSON with unescaped Unicode and one final newline in each export.
Apply [the-amazing-labyrinth-v3.patch](the-amazing-labyrinth-v3.patch) with
`patch -p1`.

BuildPlay's five-by-five variant keeps three ordered, private goals per
seat and scores at the 240-turn limit. The
[Ravensburger rulebook](https://product-files.ravensburger.cloud/manuals/664586.pdf)
describes the standard seven-by-seven race and return-home finish. The
updated variant shows the slide preview, usable entrances, reachable
destinations, each pawn on shared squares, and the result.

### The Amazing Labyrinth v5

Export the [pinned v4](https://buildplay.fun/games/9e9703ec-c229-4eaf-9516-ff98254a1dde/versions/4)
reducer as `ui.js`. Apply
[the slide-motion repair](the-amazing-labyrinth-v4-slide-motion.patch) with
`patch -p1 --fuzz=0` and restore the result to `declarative_ui.ui_code`.
The preview slides the affected tiles together. Consecutive accepted
moves use the public tile and pawn positions to animate a uniquely
identifiable slide followed by the player's move.

### Courier Chess v2

Export [pinned v1](https://buildplay.fun/games/06213cd5-06bd-4603-b407-fc22ec78e2c5/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `rules.txt` and
`ui_instructions.txt` from the published text fields. Take `unit_tests.json`
from the [original package](../declarative/courier_chess.json).
Write sorted two-space UTF-8 JSON and a final newline in each export.
Apply [courier-chess-v1.patch](courier-chess-v1.patch) with `patch -p1`.

The BuildPlay variant uses the 12 × 8 board, sliding bishops and couriers,
optional home-rank pawn doubles with en passant, automatic Fers promotion,
and a draw after 120 half-moves. Checkmate wins and stalemate draws.
Rick Knowlton's [AncientChess rules](https://veryspecial.us/free-downloads/AncientChess.com-CourierChess.pdf#page=2)
describe the historical Alfil leap, compulsory opening moves, and stalemate
as a loss. The patch keeps BuildPlay's published movement and starting
position, rejects royal-king captures, centers square targets, and displays
side to move, legal actions, checks, the last move, and the result.

### Bid Euchre v2

Export [pinned v1](https://buildplay.fun/games/991a0540-4850-4a21-a0af-f2b822cc7663/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use sorted two-space UTF-8
JSON with unescaped Unicode and a final newline on each file. Apply
[bid-euchre-v1.patch](bid-euchre-v1.patch) with `patch -p1`.
Rebuild the [authored package](../declarative/bid_euchre.json) from its
[reducer](../declarative/bid_euchre_ui.js) with
`python3 tools/build_archived_trick_games.py bid_euchre`.

The single-deck partnership rules use the same bowers and follow-suit
conventions as [Trickster Cards](https://www.trickstercards.com/home/help/bideuchre-basics.html)
and [Pagat](https://www.pagat.com/euchre/bideuch.html). BuildPlay plays a
single six-trick deal with suit-ranked bids, a forced final bid after three
passes, and the opening lead to the high bidder's left. The board shows the
standing bid, partnerships, legal cards, contract progress and the result.
Computer players pass when their estimated bid cannot beat the standing bid.
Equivalent bid objects are accepted in either property order.

### Courier Chess v3

Export `declarative_ui.ui_code` from [pinned v2](https://buildplay.fun/games/06213cd5-06bd-4603-b407-fc22ec78e2c5/versions/2)
as `ui.js`. Apply [courier-chess-v2.patch](courier-chess-v2.patch) with
`patch -p1`. The board's artwork delegates all taps to the square targets.

### Geography v2

Export [pinned v1](https://buildplay.fun/games/33377d4e-683c-46cc-b824-413fd27d3f65/versions/1)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from the other
presentation fields, and `translations.json` without synthesized English.
Write sorted two-space UTF-8 JSON with unescaped Unicode and a final newline
in each file. Apply [geography-v1.patch](geography-v1.patch) with `patch -p1`.
Rebuild the [authored package](../declarative/geography.json) from its
[presentation reducer](../declarative/geography_ui.js) with
`python3 tools/build_archived_word_games.py geography`.

BuildPlay uses an offered list of cities and seats 2–10. Players extend the
chain with an unused city that starts with the previous city's last letter.
Passing eliminates that player and the last player still in wins. See the
last-letter and no-repeat rules in [MIT's Geography game notes](https://people.csail.mit.edu/rrw/6.1400-2025/lec23-before-class.pdf#page=5)
and the [Geography Travel Game activity](https://www.education.com/activity/article/alphabet_country_game/).
The presentation distinguishes a filter with no matches from a turn with no
legal city, shows the current letter and seat status, and labels a pass with
its elimination consequence.

### Forty-Five v2

Export [pinned v1](https://buildplay.fun/games/c0c69a0e-aaec-444a-ab24-39cd675f5662/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `unit-tests.json`,
`rules.txt`, and `ui-instructions.txt`. Use sorted two-space UTF-8 JSON
with unescaped Unicode and a final newline on each file. Apply
[forty-five-v1.patch](forty-five-v1.patch) with `patch -p1`.
Regenerate the reducer in the [authored package](../declarative/forty_five.json)
with `python3 tools/build_archived_trick_games.py forty_five`.

[Bicycle](https://bicyclecards.com/how-to-play/forty-five/) and
[Pagat's Irish Twenty-Five](https://www.pagat.com/spoil5/25.html) document
the ranking and play conventions. BuildPlay uses opposite-seat partnerships,
optional pre-play trump exchange, five points per trick and a five-point
bonus for the deal's strongest winning card. The leading team wins at
45 points or more after a deal, with a ten-deal cap. The repair removes
the exchanged card from the upcard display, retains the last trick and its
points, and uses trump and led suit when computer players compare plays.

### Zertz v2

Export [pinned v1](https://buildplay.fun/games/2dcdd653-4c4e-4ad0-8046-6a9fecc81a24/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Take `unit_tests.json` from
the [original package](https://github.com/yoav-zibin/course/blob/6b41521/games/declarative/zertz.json).
Write sorted two-space UTF-8 JSON with unescaped Unicode and a final newline
in each export. Apply [zertz-v1.patch](zertz-v1.patch) with `patch -p1`.
Rebuild the [authored package](../declarative/zertz.json) from its
[reducer](../declarative/zertz_ui.js) with
`python3 tools/build_archived_hex_stacks.py zertz`.

BuildPlay uses the [Rio Grande Games standard rules](https://www.riograndegames.com/wp-content/uploads/2013/02/Zertz-Rules.pdf)
for the 37-ring setup, the shared 6/8/10 marble pool, compulsory jump chains,
and the 4/5/6 or three-of-each winning sets. It automatically claims full
islands, gives the first turn to seat one, and retains its 300-action draw cap.
Filling the final ring now credits all remaining marbles to the winner.
The table highlights legal rings and jumpers, names the active seat, and
shows the last action, capture totals and the result.

### Ruff and Honours v2

Export [pinned v1](https://buildplay.fun/games/929e4da4-cd60-4158-8b60-cba8a0ad4164/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json`
without synthesized English, and `ui-instructions.txt`. Write sorted
two-space UTF-8 JSON with unescaped Unicode and a final newline. Apply
[ruff-and-honours-v1.patch](ruff-and-honours-v1.patch) with `patch -p1`.
Regenerate the reducer in the [authored package](../declarative/ruff_and_honours.json)
with `python3 tools/build_archived_trick_games.py ruff_and_honours`.

[Cotton's account, reproduced by Cavendish](https://upload.wikimedia.org/wikipedia/commons/7/76/The_laws_and_principles_of_whist_stated_and_explained_%28IA_lawsprinciplesof00cave%29.pdf#page=50),
describes the four-card stock exchange and partnership honours. BuildPlay
plays one twelve-trick hand, gives the exchange to the dealer if the
trump ace is in the stock, and counts honours after the discard. The
repair fits the full sixteen-card opening hand on the table, tracks the
four discards, marks legal plays and the last trick winner, and explains
the final score.

### Monochromatic Chess v2

Export [pinned v1](https://buildplay.fun/games/f198a394-e6d1-407f-b839-4f625a060057/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt`, and
`ui-instructions.txt`. Take `unit-tests.json` from the
[original package](https://github.com/yoav-zibin/course/blob/d9bc777/games/declarative/monochromatic_chess.json).
Use sorted two-space UTF-8 JSON with unescaped Unicode and a final newline.
Apply [monochromatic-chess-v1.patch](monochromatic-chess-v1.patch) with
`patch -p1`. Rebuild the authored presentation from its reducer with
`python3 tools/build_archived_chess_family.py monochromatic_chess`.

The [Monochromatic Chess glossary](https://www.janko.at/Retros/Glossary/Monochromatic.htm)
documents same-color moves and attacks, and [FIDE Laws of Chess](https://handbook.fide.com/chapter/e012023)
cover the underlying checkmate, pawn promotion and en passant rules.
BuildPlay retains its explicit no-castling rule and 300-half-move draw limit.
The repair filters false checks and king captures, corrects the pawn rules,
and adds centered square targets, legal-move markers, turn and outcome
labels, and feedback about the last accepted move.

### Monochromatic Chess v3

Export `declarative_ui.ui_code` from
[pinned v2](https://buildplay.fun/games/f198a394-e6d1-407f-b839-4f625a060057/versions/2)
as `ui.js` and apply [monochromatic-chess-v2.patch](monochromatic-chess-v2.patch)
with `patch -p1`. The artwork and markers are passive so the renderer offers
only the legal square targets and promotion controls as board actions.

### Careers v2

Export [pinned v1](https://buildplay.fun/games/00e00ae5-39bc-409b-a234-f80ddc373f6b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt`, and
`ui-instructions.txt`. Take `unit-tests.json` and `description.txt` from the
[original package](https://github.com/yoav-zibin/course/blob/108b126/games/declarative/careers.json).
Write sorted two-space UTF-8 JSON with unescaped Unicode and a final newline.
Apply [careers-v1.patch](careers-v1.patch) with `patch -p1`. Rebuild the
[authored presentation](../declarative/careers_ui.js) with
`python3 tools/build_archived_path_games.py careers`.

[Parker Brothers' rules](https://www.hasbro.com/common/instruct/Careers%281956%29.PDF#page=2)
describe private success formulas and career paths. BuildPlay's published
variant uses public seat multipliers, a 20-space loop, one die, and a
240-point target. The repair corrects the catalog description, labels the
rewards and scoring, and retains the roll and landing for feedback and replay.

### Picaria v2

Export [pinned v1](https://buildplay.fun/games/d8a85dba-d277-4e3d-85c5-d447a31ea542/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui_instructions.txt` from `game_ui_rules`. Use sorted,
two-space UTF-8 JSON with a final newline. Apply [picaria-v1.patch](picaria-v1.patch)
with `patch -p1`, or regenerate the source package with
`python3 tools/build_archived_abstract_games.py picaria`.

The [Zaslavsky ruleset in Ludii](https://ludii.games/variantDetails.php?keyword=Picaria&variant=587)
uses nine points, three pieces per player and adjacent slides.
[IllumiNative and NIEA](https://www.niea.org/s/Activity113-5NIEA-Illuminative_PicariaA-Zuni-Pueblo-Math-GameFinal.pdf)
document variations in when the center can be used. BuildPlay opens the
center after the first two placements and draws after 200 total moves.
The revised board identifies the active player, marks the closed center,
supports tap and drag slides, and emphasizes the latest move and winning line.

### Yahtzee v2

Export [pinned v1](https://buildplay.fun/games/fa3650a5-ef8e-4688-9306-ffa270baecd5/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt`,
`ui-instructions.txt`, and `all-state-public.json`. Take `unit-tests.json`
from the [original package](https://github.com/yoav-zibin/course/blob/4152994/games/declarative/yahtzee.json).
Use sorted two-space UTF-8 JSON with unescaped Unicode and a final newline.
Apply [yahtzee-v1.patch](yahtzee-v1.patch) with `patch -p1`. Rebuild the
authored package with `python3 tools/build_archived_table_sheets.py yahtzee`.

[Hasbro's rulebook](https://www.hasbro.com/common/instruct/yahtzee.pdf)
describes thirteen rounds, up to three rolls per turn, the upper bonus and
repeat-Yahtzee Joker rules. BuildPlay retains its two- to six-player variant
with regular category scoring on every roll. The new scorecard shows the
active player, playable scores, held dice, the last score and the result.
Rerolling applies the chosen holds in one move.

### Bavarian Tarock v2

Export [pinned v1](https://buildplay.fun/games/a0f4e7d3-1cca-46c9-aeca-0edafae9d65a/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json`
without synthesized English, and `description.txt`, `rules.txt`, and
`ui-instructions.txt` from the public description, logic rules, and UI rules.
Use LF endings, sorted two-space UTF-8 JSON, and a final newline. Apply
[bavarian-tarock-v1.patch](bavarian-tarock-v1.patch) with `patch -p1` and
reassemble with the original authoring fields.

[The International Playing-Card Society article](https://www.academia.edu/143035225/German_Tarok_Part_2_Bavarian_Tarock)
describes Bavarian Tarock as a family of point-trick contract games. The
[ASS Altenburger Bavarian deck](https://www.spielkarten.com/produkt/fsc-schafkopf-tarock-bayerisches-bild/)
has 36 cards. BuildPlay retains its simplified three- or four-seat game,
with a 32-card deck, random trump, eight tricks, and shared first place on
a tie. The new table keeps the full hand and latest completed trick visible,
shows the led suit and turn, and marks legal cards for direct taps.

### Lamlameta v2

Export [pinned v1](https://buildplay.fun/games/1aae4e31-7962-4211-ab02-082390a310b4/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `unit-tests.json` from
the authoring package. Use LF endings, sorted two-space UTF-8 JSON, and one
trailing newline per file. Apply [lamlameta-v1.patch](lamlameta-v1.patch) with
`patch -p1`. Regenerate the presentation with
`python3 tools/build_archived_mancala_games.py lamlameta`.

BuildPlay uses the single-round rules described by [Mancala World](https://mancala.fandom.com/wiki/Lamlameta).
The [Digital Ludeme Project reconstruction](https://ludii.games/details.php?keyword=Lamlameta)
records a prescribed opening and subsequent rounds. The repair centers taps
on the visible pits, names the active player, and shows the last start and
landing pits and each seat's scoring gain, including the end-of-game sweep.

### Crown and Anchor v2

Export [pinned v1](https://buildplay.fun/games/0c6a571b-3060-4779-9844-4681e54323fc/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Use LF endings, sorted two-space UTF-8 JSON,
and one trailing newline per file. Apply
[crown-and-anchor-v1.patch](crown-and-anchor-v1.patch) with `patch -p1`.
Regenerate the presentation with
`python3 tools/build_archived_dice_games.py crown_and_anchor`.

[Parker Brothers’ rule sheet](https://gamecatalog.org/rules/ParkerBrothers_AceyDucey_qu.pdf#page=4)
and the [Western Australian rules](https://cits.wa.gov.au/docs/default-source/racing-gaming-and-liquor/gaming/rules-of-the-game/crown-and-anchor-rules.pdf)
describe the six symbols, three dice, and how hits pay according to the
number rolled. BuildPlay keeps its two-seat, eight-round virtual-points
variant. The table names the current player, shows the stake and symbol
choices together, identifies the previous wager, highlights matching dice,
and shows the result with the correct final round.

### Kitsune Bakuchi v2

Export [pinned v1](https://buildplay.fun/games/3e23d402-86bb-4c16-a5c1-0186cc262f0c/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `ui-instructions.txt`,
and `translations.json` without synthesized English. Use LF endings,
sorted two-space UTF-8 JSON, and one trailing newline per file. Apply
[kitsune-bakuchi-v1.patch](kitsune-bakuchi-v1.patch) with `patch -p1`.
Regenerate the repository package with
`python3 tools/build_archived_dice_games.py kitsune_bakuchi`.

[Teruko Craig’s note in Musui’s Story, p. 167](https://leftypol.org/anime/src/1771556152641-1.pdf#page=188)
records the return of four times the stake for a triple. BuildPlay uses its
two-player, eight-rolls-per-player points variant. The repair puts the three
legal wagers on the board as direct roll actions, names the current player
and the previous bettor, distinguishes triples from misses, and shows the
winner or draw after round eight.

### Ultimate tic-tac-toe v2

Export [pinned v1](https://buildplay.fun/games/446bf79e-06e9-485d-b2a3-00bd93868dfb/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `unit-tests.json`
from the authoring package. Use LF endings, sorted two-space UTF-8 JSON, and
one final newline per file. Apply [ultimate-tic-tac-toe-v1.patch](ultimate-tic-tac-toe-v1.patch)
with `patch -p1`. Regenerate the presentation with
`python3 tools/build_archived_abstract_games.py ultimate_tic_tac_toe`.

BuildPlay uses [Ben Orlin's revised closed-board rules](https://mathwithbaddrawings.com/2013/06/16/ultimate-tic-tac-toe/),
including the free choice after being sent to a won or full board as documented
by [Transum](https://www.transum.org/software/game/ultimate/noughts_and_crosses.asp).
The repair centers each tap target, highlights the required mini-board,
marks won and drawn boards, and identifies the turn and winning line. The
rules engine records the latest accepted square for move feedback and replay.

### Cookie Fu v2

Export [pinned v1](https://buildplay.fun/games/075567c0-7fa4-4e6d-930a-587c81cb53e2/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, `ui-instructions.txt` from `game_ui_rules`, and
`all-state-public.json`. Take `unit-tests.json` from the
[original package](https://github.com/yoav-zibin/course/blob/108b126/games/declarative/cookie_fu.json).
Use LF endings, sorted two-space UTF-8 JSON, and one trailing newline per
file. Apply [cookie-fu-v1.patch](cookie-fu-v1.patch) with `patch -p1`.
Rebuild the authored UI with `python3 tools/build_archived_dice_games.py cookie_fu`.

[Blue Kabuto's Dynasty Edition](https://bluekabuto.com/cookiefu/cookiefu_retail.html)
uses Fortune and Fu dice for combat. BuildPlay keeps its existing two- or
three-player scoring duel with three ordinary dice. The repair shows dice
and round results together, marks the legal reroll, keeps triple rolls for
computer seats, and enables public-state pass-and-play.

### Tarneeb v2

Export [pinned v1](https://buildplay.fun/games/d850314f-3702-4616-8ce0-ff8beecc0365/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Take `unit-tests.json`
from the [original authoring package](https://github.com/yoav-zibin/course/blob/b921ecd/games/declarative/tarneeb.json).
Use LF endings, sorted two-space UTF-8 JSON, and one trailing newline per
file. Apply [tarneeb-v1.patch](tarneeb-v1.patch) with `patch -p1`. Regenerate
the authored presentation with `python3 tools/build_archived_trick_games.py tarneeb`.

The [Jawaker rules](https://blog.jawaker.com/en/tarneeb-rules-en/) and
[VIP Jalsat rules](https://casualino-jsc.helpshift.com/hc/en/8-vip-jalsat/faq/313-tarneeb-rules/?p=all)
document partnerships, bidding, and trump priority. [Pagat](https://www.pagat.com/auctionwhist/tarneeb.html)
also records clockwise play and a forced dealer bid as variants. BuildPlay
keeps its single deal of 13 tricks, clockwise auction, permanent passes,
and required bid after three opening passes. Every trump now outranks the
led suit. The table groups partners, shows legal actions and trick counts,
and retains the last completed trick and contract result.

### DVONN v2

Export [pinned v1](https://buildplay.fun/games/7b0eae77-7151-4913-a264-afe8c087fde5/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`. Export
`unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/dvonn.json).
Write sorted two-space UTF-8 JSON and end each file with one LF. Apply
[dvonn-v1.patch](dvonn-v1.patch) with `patch -p1 --fuzz=0`. The complete
authoring package is [dvonn.json](../declarative/dvonn.json).

BuildPlay starts from a fixed, filled 37-cell board. The official game uses
49 cells and an alternating placement phase. The repair applies the official
six-neighbour blocking rule, adds legal tap and drag actions, and shows stack
ownership, DVONN pieces, controlled totals, disconnects, and skipped turns.
[GIPF Project rules](https://www.gipf.com/dvonn/rules/rules.html) ·
[Rio Grande Games rulebook](https://www.riograndegames.com/wp-content/uploads/2013/02/DVONN-Rules.pdf)

### PÜNCT v2

Export [pinned v1](https://buildplay.fun/games/c9f88673-b2c0-45f5-98c0-8e742e4ba681/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `ui-instructions.txt` from
`game_ui_rules`, and `all-state-public.json`. Take `unit-tests.json` from the
[original authoring package](https://github.com/yoav-zibin/course/blob/b921ecda1687f2eb3265e006a3d94aac6eba9fcf/games/declarative/punct.json).
Use LF endings, sorted two-space UTF-8 JSON, and one final newline per file.
Apply [punct-v1.patch](punct-v1.patch) with `patch -p1`. Regenerate the
presentation with `python3 tools/build_archived_strategy_boards.py punct`.

The [Project GIPF rules](https://www.gipf.com/punct/rules/PUNCT_english.pdf)
and [Rio Grande rulebook](https://www.riograndegames.com/wp-content/uploads/2013/02/PUNCT-Rules.pdf)
describe Basic PÜNCT. BuildPlay retains its interchangeable triangle anchors,
no-legal-move draw, and 300-move cap. The board shows reserve shapes, legal
anchors and their three-dot previews, the latest piece, and the winning
chain. The public board and reserves enable pass-and-play. The no-legal-move
draw uses the same move enumeration as the generators.

### Ultimate tic-tac-toe v3

Export the `declarative_ui.ui_code` from [pinned v2](https://buildplay.fun/games/446bf79e-06e9-485d-b2a3-00bd93868dfb/versions/2)
as `ui.js` with LF endings and one final newline. Apply
[ultimate-tic-tac-toe-v2.patch](ultimate-tic-tac-toe-v2.patch) with `patch -p1`.
Regenerate using the v2 command above. The decorative tiles declare no
actions so the renderer sends taps to the centered legal targets.

### Brandubh v2

Export [pinned v1](https://buildplay.fun/games/1becec3e-be31-4c5f-9427-53a8e7a5f8fd/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `unit-tests.json` from the
authoring `unit_tests`, and `ui-instructions.txt` from `game_ui_rules`.
Use LF endings, sorted two-space UTF-8 JSON, and a trailing newline. Apply
[brandubh-v1.patch](brandubh-v1.patch) with `patch -p1`, then reassemble
with the retained authoring fields. Regenerate the authored presentation with
`python3 tools/build_archived_tafl_games.py brandubh`.

The [World Tafl Federation rules](https://aagenielsen.dk/brandubh2_rules_en.pdf)
describe the two sides, rook-like movement, sandwich captures, corner escape,
and defeat when a side cannot move. [LUDOS rules](https://c.tabletopia.com/games/ludos-europe/rules/brandubh-rules/en)
also describe stronger king capture on the edge. BuildPlay retains its
existing attacker setup, four-sided king capture (including hostile squares
and the edge), and 160-move draw cap. A blockade takes precedence over the cap,
and a corner escape resolves ordinary captures on the winning move. The board
shows playable pieces, centered destinations, the last slide and captures,
and the reason the game ended.

### Paskahousu v2

Export [pinned v1](https://buildplay.fun/games/a7f46897-8402-48b3-9496-4dcb805a356b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`unit-tests.json` from the authoring examples and schemas, and
`translations.json` without synthesized English. Use LF endings, sorted
two-space UTF-8 JSON, and final newlines. Apply
[paskahousu-v1.patch](paskahousu-v1.patch) with `patch -p1` and retain the
remaining import fields. Regenerate the reducer with
`python3 tools/build_archived_shedding.py paskahousu`.

[Pagat](https://www.pagat.com/beating/paskahousu.html) and
[Paskahousu.net](https://paskahousu.net/saannot/) document the face-up shedding
game and its table rules. BuildPlay starts with seat one and an open lead,
allows picture cards from seven upward, clears on four matching cards including
twos, and draws at 200 turns. The repair accepts any legal set of matching
cards, keeps large hands within the board, and shows the active seat, pile and
stock sizes, previous action, and result.

### Kriegspiel v2

Export [pinned v1](https://buildplay.fun/games/ed77f01c-c3c1-4c59-806f-0e7e2171cb37/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules`. Use LF endings, sorted two-space UTF-8 JSON, and final
newlines. Apply [kriegspiel-v1.patch](kriegspiel-v1.patch) with `patch -p1`
and retain the other import fields. Regenerate the reducer with
`python3 tools/build_archived_chess_family.py kriegspiel`.

The [ICGA rules for Wild 16](https://www.game-ai-forum.org/icga-tournaments/event_info.php?id=20)
and [FIDE Laws of Chess](https://handbook.fide.com/chapter/e012023) provide the
reference for private retries and chess movement. BuildPlay uses its own
referee announcements and a 300-half-move cap. The repair centers the tap
targets, shows source and attempt markers, keeps check visible after a refusal,
orients the board to the viewer, and removes every promotion choice for a
refused route.

### Alea Evangelii v2

Export [pinned v1](https://buildplay.fun/games/cedd2728-9fd9-4bd6-89b7-bbd3975fe7f3/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Take `unit-tests.json`
from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/94c61c5/games/declarative/alea_evangelii.json).
Use LF endings, sorted two-space UTF-8 JSON, and a final newline for each
file. Apply [alea-evangelii-v1.patch](alea-evangelii-v1.patch) with
`patch -p1`, then reassemble with the retained import fields. Regenerate
the authored presentation with `python3 tools/build_archived_tafl_games.py alea_evangelii`.

[Damian Walker’s Cyningstan leaflet](https://www.scribd.com/document/467950705/Alea-Evangelii-pdf)
describes the 19×19 reconstruction and its sixteen corner escape spaces.
BuildPlay uses the published attacker-first setup, a castle that pieces may
cross but never reenter, and its own king-capture and 400-move draw rules.
A king next to the castle requires three attackers. A corner escape resolves
captures on the winning move, and a blockade takes precedence over the draw
cap. The board shows the active side, playable pieces, centered destinations,
the last slide and captures, and the reason for the result.

### The Fox in the Forest v2

Export [pinned v1](https://buildplay.fun/games/16f8faec-a6f1-4313-aaae-b34321c78c16/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `examples.json` from
the authoring `unit_tests`. Use LF endings, sorted two-space UTF-8 JSON, and
final newlines. Apply [fox-in-the-forest-v1.patch](fox-in-the-forest-v1.patch)
with `patch -p1` and reassemble with the original import fields. Regenerate the
authored reducer with `python3 tools/build_archived_trick_games.py fox_in_the_forest`.

The [Foxtrot Games rulebook and tutorial](https://foxtrotgames.com/forest/tutorial/)
and [publisher FAQ](https://foxtrotgames.com/forest/faq/) explain follow-suit,
the odd-rank abilities, and when a new decree takes effect. BuildPlay keeps
its fixed three-round, two-seat match and final-round points tiebreak.
The board highlights legal cards, distinguishes the three suits, explains
the current decision, and carries the last trick and points across a redeal.
A Fox played from an emptying hand advances play immediately because there
is no card to exchange.

### Burgle Bros. v2

Export [pinned v1](https://buildplay.fun/games/b293f444-e995-4965-b3c2-edb517ccc388/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui-instructions.txt` with a final LF. Use sorted two-space UTF-8 JSON with a
final LF and preserve the JavaScript line endings. Apply
[the repair](burgle-bros-v1.patch) with `patch -p1 --fuzz=0` and restore
`ui.js` to `declarative_ui.ui_code`. Regenerate the authored presentation with
`python3 tools/build_archived_campaign_boards.py burgle_bros`.

The floor tabs enlarge rooms and highlight legal destinations. The board gives
the active seat, action points, guard patrol and heist progress, and decisions
use the actual room or card name. Falling through a newly revealed Walkway
does not charge stealth for landing on a guard. BuildPlay retains the Bank
Job, basic specialists, the connected wall layout, and two to four seats.
[Fowers Games](https://www.fowers.games/collections/coopgames/products/burgle-bros) ·
[Second-printing rules](https://board-game-rules.com/wp-content/uploads/2025/01/burgle-bros_Official-Rules.pdf#page=12).

### Back to the Future: Back in Time v2

Export [pinned v1](https://buildplay.fun/games/d5ea11bf-5b48-4fb2-a61d-e106d182e874/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules`. Use LF endings, sorted two-space UTF-8 JSON, and a
trailing newline per file. Apply
[back-to-the-future-back-in-time-v1.patch](back-to-the-future-back-in-time-v1.patch)
with `patch -p1`. Regenerate the authored UI with
`python3 tools/build_archived_campaign_boards.py back_to_the_future_back_in_time`.

[Funko's rulebook](https://funko.com/on/demandware.static/-/Sites-funko-master-catalog/default/dw04d5329d/images/Games%20PDFs/48720_Back-to-the-Future_Instructions.pdf)
covers the 2020 cooperative game for two to four players. BuildPlay retains
its finite Movement and Opportunity decks and the shared outcome at 10:04.
A Reroll All Power tile can reroll locked Biffs once per challenge. The team
can identify its current decision, legal movement destinations, card
requirements, dice results, track progress, and the reason for defeat.

### Julepe v2

Export [pinned v1](https://buildplay.fun/games/aca8e496-7df6-4503-b4a4-f7d66894d325/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use LF endings, sorted
two-space UTF-8 JSON, and final newlines. Apply
[julepe-v1.patch](julepe-v1.patch) with `patch -p1`. Regenerate the authored
reducer with `python3 tools/build_archived_trick_games.py julepe`.

[Fournier's rules](https://www.nhfournier.es/como-jugar/julepe/) document the
40-card deck, ranks, and trick-taking obligations. [Ludoteka's rules](https://www.ludoteka.com/juegos/julepe/reglas)
document the forced dealer, voluntary trump ace, and defense rules. BuildPlay
keeps three players, three deals, captured card points for meeting the trick
target, and a ten-point penalty for falling short, with the defender exempt
from the penalty. A dealer facing a single entrant is forced and needs two
tricks even when the dealer has the trump ace. The board explains decisions
and exchanges, marks legal cards, and carries the last trick and deal scores
across a redeal.

### Quartermaster General v2

Export [pinned v1](https://buildplay.fun/games/6eae05a7-d6a4-4d4d-91d8-4e04eb4c137a/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui-instructions.txt` from `game_ui_rules`.
Take `examples.json` from the v1 authoring package's `unit_tests`.
Use LF endings, sorted two-space UTF-8 JSON, and one final newline per file.
Apply [quartermaster-general-v1.patch](quartermaster-general-v1.patch) with
`patch -p1` and retain the other import fields. The editable reducer is
[quartermaster_general_ui.js](../declarative/quartermaster_general_ui.js).

[Ares Games’ WW2 Second Edition](https://www.aresgames.eu/games/euro-games/ww2-quartermaster-general)
uses national decks, supply lines, and team scoring. BuildPlay keeps its
two-to-three-player, eight-region, eight-round variant with seven units
per player and dice combat. The repair shows linked regions, legal
placements and attacks, standings, reserves, and battle results. The written
rules now specify the defender's bonus, ties, and casualties. When the
computer has no preferred attack, it considers every legal placement
before passing, even if all placements have negative heuristic scores.

### Dai Shogi v2

Export [pinned v1](https://buildplay.fun/games/feb7e6e8-6c87-4a3e-9494-38f4b1065f73/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `rules.txt` from
`game_logic_rules`. Use the v1 authoring package's `unit_tests` for
`examples.json`. Use LF endings, sorted two-space UTF-8 JSON and final
newlines. Apply [dai-shogi-v1.patch](dai-shogi-v1.patch) with `patch -p1`.
The authored server and UI sources are in `games/declarative`. Regenerate
the checked-in package with `python3 tools/build_archived_shogi_games.py dai_shogi`.

The [Shogizu reconstruction](https://www.jstage.jst.go.jp/article/jiiars/1/1/1_117/_article/-char/en)
and [Eric Silverman's rules guide](https://drericsilverman.com/2020/04/13/dai-shogi-part-i-how-to-play/)
document historical and modern reconstructions of the 15×15 game.
BuildPlay keeps its 54 pieces per side, reserve drops, three-rank
promotion zone, single-jump Lion and 40-ply cap. The repair centers taps
and shows legal sources, capture squares, the acting seat, last move and
result. Captured promotions return to their base type, promoted pieces
cannot promote again, and the Drunk Elephant can step backward diagonally.
A decisive result takes precedence over the move cap.

### Heian shogi v4

Export [pinned v1](https://buildplay.fun/games/1fc83356-d005-4199-a90c-f57b8a6d6a90/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`ui_instructions.txt` from `game_ui_rules`, and `translations.json` without
synthesized English. Use the pinned v1 authoring package's `unit_tests` for
`unit_tests.json`. Use sorted two-space UTF-8 JSON and LF endings. Use one
trailing newline for JSON and instruction text, and retain the JavaScript
as exported. Apply [heian-shogi-v1.patch](heian-shogi-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the checked-in package with
`python3 tools/build_archived_shogi_games.py heian_shogi`.

BuildPlay uses the 9×8 reconstruction with six piece types and no drops.
Capturing the king or reducing the opponent to a bare king wins. Fourfold
repetition and a 150-ply cap draw. The board shows the acting player, legal
sources, capture destinations, promotion choices, and the last move.
Tap targets are centered on their squares. Selecting a piece focuses the
board on that piece and its legal destinations.
[Japan Shogi Association history](https://www.shogi.or.jp/history/story/) ·
[Historical reconstruction and the Nichūreki rules](https://www.jstage.jst.go.jp/article/jsiamt/10/4/10_KJ00002977591/_pdf/-char/en#page=2)

### Last Card v2

Export [pinned v1](https://buildplay.fun/games/4d37e30c-ca2d-428a-99b7-54dafac49cb2/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui_instructions.txt` from `game_ui_rules`. Use sorted
two-space UTF-8 JSON and final newlines. Apply [last-card-v1.patch](last-card-v1.patch)
with `patch -p1`. Rebuild the checked-in package from its
[reducer](../declarative/last_card_ui.js) with
`python3 tools/build_archived_pile_games.py last_card`.

[Gibsons' rules](https://gibsonsgames.co.uk/en-eu/blogs/news/5-weeks-of-playing-cards-how-to-play-last-card)
document suit and rank matching, wild aces, and draw penalties that stack by
rank. [Two Player Cards](https://twoplayercards.com/last-card) documents the
New Zealand ten as a skip. BuildPlay deals seven cards to two through five
seats, uses same-rank stacking for 2s and 5s, skips on a 10, and ends after an
empty hand or 200 turns. The board makes legal card faces directly tappable,
shows the active seat and draw penalty, guides suit selection, displays
public last-turn feedback, and identifies why the round ended.

### One Card v2

Export [pinned v1](https://buildplay.fun/games/479776b1-03bd-4fa6-945d-57f613958aff/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Take `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/9902ff2e538f48a00b7b24d03bce80f040a67c97/games/declarative/one_card.json).
Use sorted two-space UTF-8 JSON and one final LF per file.
Apply [one-card-v1.patch](one-card-v1.patch) with `patch -p1 --fuzz=0`.
Rebuild the [authoring package](../declarative/one_card.json) with
`python3 tools/build_archived_pile_games.py one_card`.

[Playfulo's One Card guide](https://playfulo.com/en/games/one-card) describes
a Classic K +2 and A +3 option, and [Funsoft's rules](https://funsoft.app/onecard/)
document other house variants. BuildPlay keeps a 52-card deck, seven-card
hands for two to five players, a wild 7, J skips, Q reverses, K +2, A +3,
same-rank attack stacking and a 200-turn cap. The repair ensures a plain
opening discard, enlarges card targets, makes suit selection exclusive,
shows draw penalties and actual draws, and explains the outcome.

### Armenian Draughts v2

Export [pinned v1](https://buildplay.fun/games/9d23beb9-2fb7-485c-b624-844148f72402/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and the public description,
rules and UI instructions as `description.txt`, `rules.txt` and
`ui_instructions.txt`. Take `unit_tests.json` from the
[v1 source package](https://github.com/yoav-zibin/course/blob/17f624ee8a87cc2f877b06091b86d81721fe4df5/games/declarative/armenian_draughts.json).
Write sorted two-space UTF-8 JSON and end each file with a newline. Apply
[armenian-draughts-v1.patch](armenian-draughts-v1.patch) with `patch -p1`.
Rebuild the [authored package](../declarative/armenian_draughts.json) with
`python3 tools/build_archived_chess_family.py armenian_draughts`.

The repair follows the [MindSports playable Tama rules](https://www.mindsports.nl/index.php/on-the-evolution-of-draughts-variants/draughts-variants/503-tama-armenian-draughts).
[The Digital Ludeme Project](https://ludii.games/variantDetails.php?keyword=Tama&variant=1517)
independently documents forward diagonal steps, straight-only captures and
majority capture, with a historical mid-turn promotion variant. In BuildPlay
a man finishes its route before promotion. The 200-turn draw cap applies
after checking for a win by capture or blockade. The board marks legal
pieces and landing squares, previews the capture route, shows whose turn it
is, and displays the last accepted move and outcome.

### Poch v2

Export [pinned v1](https://buildplay.fun/games/5ea5eed5-8748-431c-acd2-4c7343462312/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_logic_rules`
and `game_ui_rules` as `rules.txt` and `ui_instructions.txt`. Export the
original approved examples and schemas from the authoring package as
`unit_tests.json`. Use sorted two-space UTF-8 JSON and end each file with a
newline. Apply [poch-v1.patch](poch-v1.patch) with `patch -p1`.
Regenerate the checked-in UI with `python3 tools/build_archived_trick_games.py poch`.

[Poch by Philos](https://www.philosshop.de/media/spielanleitungen/3188.pdf)
documents matching-rank bids, the pay-suit tiebreak and the winning bidder's
lead. [Pagat's modern Poch rules](https://www.pagat.com/stops/poch.html)
describe ascending same-suit runs and the last player leading again at a stop.
BuildPlay plays one deal for three to five players with automatic pay-suit
rewards, one-coin bids and clockwise passes during shedding. The repair
applies the bid tiebreak, gives the winner first lead, keeps a run going when
its last player holds the next card, and shows legal cards, moves and scores.

### Battle Sheep v2

Export [pinned v1](https://buildplay.fun/games/2421b144-2f50-4c51-acd5-61b58ef87e90/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt`,
`ui-instructions.txt`, and `tutorial.json` with the HTML and text fields.
Use sorted two-space UTF-8 JSON and final newlines. Apply
[battle-sheep-v1.patch](battle-sheep-v1.patch) with `patch -p1`.
Rebuild the [authored package](../declarative/battle_sheep.json) with
`python3 tools/build_archived_hex_tactics.py battle_sheep`.

[Blue Orange’s illustrated rules](https://blueorangegames.eu/wp-content/uploads/2017/05/BATTLE-SHEEP_rules_ML.pdf#page=2)
specify farthest-stop slides and a largest connected herd tiebreak.
BuildPlay uses a fixed 32-hex board for two to four players, with
16 sheep per player and edge placement. The repair restores the tiebreak,
shows running pasture counts and ownership symbols, marks the last move,
and replaces the long list of split quantities with Fewer and More controls.

### Black Maria v2

Export [pinned v1](https://buildplay.fun/games/c0607c4d-a19a-4412-af32-2735b11d06ee/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code` or absent
optional fields, `translations.json` without synthesized English, and
`rules.txt`. Use the v1 authoring package's tutorial and approved examples
with schemas as `tutorial.json` and `unit-tests.json`. Write sorted two-space
UTF-8 JSON with LF endings and one final newline per file. Apply
[black-maria-v1.patch](black-maria-v1.patch) with `patch -p1` and reassemble
with the other authoring fields. Regenerate the checked-in JavaScript from
its authored sources with `python3 tools/build_archived_trick_games.py black_maria`.

[Pagat's Black Maria rules](https://www.pagat.com/reverse/hearts.html#blackmaria)
and [Brisbane Cards' house rules](https://brisbanecards.org/wp-content/uploads/2024/04/black-maria-bc-house-rules.pdf)
document the 17-card three-player deal and the 43-point penalty schedule.
BuildPlay plays the dealt hands directly, allows any opening lead, rotates
the opening seat, and finishes the deal before applying the 100-point match
limit. The repair seeds shuffles from the match, keeps completed tricks
visible, and shows legal cards, the active player, penalties and the result.

### Phom v2

Export [pinned v1](https://buildplay.fun/games/80ff4b00-d69e-405e-82c1-4bba47032a36/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt`,
`ui-instructions.txt`, and `unit-tests.json` from the approved examples and
schemas. Use sorted two-space UTF-8 JSON and final newlines. Apply
[phom-v1.patch](phom-v1.patch) with `patch -p1` and retain the other import
fields. Regenerate the checked-in scripts with
`python3 tools/build_archived_meld_actions.py phom`.

BuildPlay keeps its two-player, one-deal variant with four rounds, ace-low
runs, móm and the earlier final discard tiebreak. Layoffs and betting remain
outside this variant. Eaten cards must stay in distinct phoms, consistent with
[VinaGames](https://www.vinagames.com/phom.php).
[Pipo Game](https://pipo.game/phom) documents the same meld types and
ace-low runs, with optional rules beyond this variant. The updated table shows
the turn, round, legal choices, latest discard or take, and showdown reason.

### Arimaa v5

Export [pinned v4](https://buildplay.fun/games/3b2be137-e8dc-4226-aa2b-205e7a83ed9e/versions/4)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt`,
`ui-instructions.txt`, and `unit-tests.json` from the approved examples and
schemas. Keep the JavaScript's existing line endings and use sorted
two-space UTF-8 JSON with a final newline. Apply [arimaa-v4.patch](arimaa-v4.patch)
with `patch -p1` and reassemble with the original import fields.

The [official rules](https://arimaa.com/arimaa/learn/rulesIntro.html) and
[Z-Man rulebook](https://arimaa.com/arimaa/rules/Zman_Arimaa_Rules.pdf)
describe the four-step budget, freezing, traps, and rabbit goals. BuildPlay
keeps its fixed opening, straight pushes, immediate rabbit results,
permitted repetition, and 300-action cap. The board distinguishes legal
steps, pushes and pulls, names the active side, and reports the last action,
trap captures, and result. Blockade is checked before the draw cap and
simultaneous rabbit elimination favors the mover. The computer scores
resulting positions for advancement and trap losses.

For v6, export the `boards` array from
[pinned v5](https://buildplay.fun/games/3b2be137-e8dc-4226-aa2b-205e7a83ed9e/versions/5)
as sorted two-space UTF-8 JSON with a final newline. Apply
[arimaa-v5.patch](arimaa-v5.patch) to `boards.json` with `patch -p1`.
The darker board makes the Portal's legal-piece and selected-piece outlines
visible against both square colors.

### Torres v2

Export [pinned v1](https://buildplay.fun/games/73e79881-6c81-40d8-a245-73ce31980fd5/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt`,
`ui-instructions.txt`, and `unit-tests.json` from its authoring package. Keep
the JavaScript line endings and use sorted two-space UTF-8 JSON with a final
newline. Apply [torres-v1.patch](torres-v1.patch) with `patch -p1` and retain
the other import fields. The checked-in reducer is
[torres_ui.js](../declarative/torres_ui.js).

The [HUCH! rulebook](https://www.spielezar.ch/modules/genzo_zar/views/pdf/spielregeln-torres.pdf#page=13)
describes three phases of castle building and knight movement. BuildPlay's
simplified area-control variant uses seven linked regions, dice combat,
two to four seats and eight rounds. The repair displays the links, legal
placements and attack steps, reserves, points, dice and battle totals,
and final standings. The computer considers every legal placement before
falling back to Pass. The written rules explain the existing defender tie
advantage and troop losses.

### Snort v2

Export [pinned v1](https://buildplay.fun/games/095305a9-e461-4cc1-8f0c-acbe8d85b82b/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Use two-space sorted UTF-8 JSON and final
newlines. Apply [snort-v1.patch](snort-v1.patch) with `patch -p1` and retain
the other import fields. Regenerate the checked-in package with
`python3 tools/build_archived_abstract_games.py snort`.

[Schaefer's description of Snort on graphs](https://www.sciencedirect.com/science/article/pii/0022000078900454/pdf#page=17)
documents the opposite-color adjacency restriction and the first player
without a move losing. BuildPlay uses a 5×5 grid with edge adjacency and
Blue first. The repair centers legal targets, makes artwork passive, and
shows the active color, blocked squares, recent placements and the result.

### Brisca v2

Export [pinned v1](https://buildplay.fun/games/19bbb1b5-2005-42c6-b751-c20a279e5906/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `unit-tests.json`
from the original authoring package. Keep JavaScript line endings and use
sorted two-space UTF-8 JSON with a final newline. Apply
[brisca-v1.patch](brisca-v1.patch) with `patch -p1` and keep the other
authoring fields. The checked-in UI is rebuilt with
`python3 tools/build_archived_trick_games.py brisca`.

[Fournier's Brisca rules](https://www.nhfournier.es/como-jugar/brisca/)
describe unrestricted card play, the trump and led-suit order, drawing
with the winner first, and a 60–60 draw. BuildPlay plays one two-player
hand with French suits, seat 0 opening, and no trump exchanges or claims.
The repair uses the platform's match-seeded shuffle and shows legal cards,
the active player, stock, trick points, and the final score.

For v3, export `ui.js` from
[pinned v2](https://buildplay.fun/games/19bbb1b5-2005-42c6-b751-c20a279e5906/versions/2)
and apply [brisca-v2.patch](brisca-v2.patch) with `patch -p1`.
The browser audit found that the card artwork intercepted the separate
tap target. Legal cards now handle taps directly.

### Oath v2

Export [pinned v1](https://buildplay.fun/games/a7a50baf-7676-4713-a039-8114154c4e12/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Trim trailing JavaScript newlines to one final
newline. Use two-space sorted UTF-8 JSON with final newlines. Apply
[oath-v1.patch](oath-v1.patch) with `patch -p1` and retain the other import
fields. The presentation source is
[archived_oath_ui.js](../declarative/archived_oath_ui.js).

The four-player first-game setup and Chronicle follow the base
[Law of Oath](https://nastol.io/storage/games/files/oath_chronicles_of_empire_and_exile/667361/Oath_Law_of_Oath.pdf)
with BuildPlay's existing digital conventions. The board groups sites by
region, labels the current decision and the turn owner, and shows the game
winner during Chronicle cleanup. Short decision lists are immediately
available. Pawns keep their identity across travel, and players awaiting
board selection in the next game have valid neutral seat markers.

### Ludo v2

Export [pinned v1](https://buildplay.fun/games/d6a745c7-bec1-4d0a-9ad5-901896d5ff91/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `unit-tests.json` with the
approved examples and schemas, and `images.json` with the cover and illustrations.
Keep the JavaScript line endings and use sorted two-space UTF-8 JSON with
final newlines. Apply [ludo-v1.patch](ludo-v1.patch) with `patch -p1` and
retain the other import fields. Regenerate the package with
`python3 tools/build_catalog_additions.py ludo`.

[Funskool](https://funskoolindia.com/wp-content/uploads/2024/09/Ludo_Instructions.pdf)
documents six-to-enter, an extra roll on a six, capture on landing and an
exact finish. [Lotus Ludo](https://lotusludo.com/guides/ludo-rules) documents
shared safe starts and star squares. BuildPlay supports two to four seats
with fixed clockwise order, automatic rolls, sharing at those safe squares,
no blockades or three-sixes penalty, and a win for the first four pawns home.
The repair separates the opening and first move draws in numeric-seed play,
makes the active color and available moves visible, keeps the previous roll
and action on the board, and replays moves along the track.

### Go Fish (Rank Duel) v2

Export [pinned v1](https://buildplay.fun/games/c6611d6c-f853-4f61-a521-28f3a0838948/versions/1)
as `ui.js`, `boards.json`, `viewport.json`, `piece_types.json`,
`strings.json` and `translations.json` without synthesized English. Use
sorted two-space UTF-8 JSON and one final newline for each file. Apply
[go-fish-rank-duel-v1.patch](go-fish-rank-duel-v1.patch) with `patch -p1`
and retain the original rules and other authoring fields.

[Bicycle Cards](https://bicyclecards.com/how-to-play/go-fish/) documents
the seven-card duel, asking for a held rank, and four-card books.
[Pagat](https://www.pagat.com/quartet/gofish.html) documents ending and
refill variants. Rank Duel automatically draws one card for an empty
hand when possible, keeps the turn after a transfer or matching draw,
and scores by books after all 13 are laid down or a required draw is
unavailable. The repair makes the rank cards directly tappable, splits
long hands into two rows, and shows turn ownership, request and draw
results, completed books, and final book totals.

### Zwikken v2

Export [pinned v1](https://buildplay.fun/games/75c9c93a-8502-4c8d-93b3-88d878926d74/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `unit-tests.json`,
and `text.json` containing `description`, `rules`, `tutorial` and
`ui_instructions`. Use sorted two-space UTF-8 JSON with final newlines
and preserve JavaScript line endings. Apply [zwikken-v1.patch](zwikken-v1.patch)
with `patch -p1` and retain the other import fields. Regenerate the checked-in
package with `python3 tools/build_archived_trick_games.py zwikken`.

[Parlett’s Dutch Zwikken rules](https://www.rexresearch1.com/CardGamesLibrary/PenguinBookCardGames.pdf#page=193)
describe the 20-card deck, three cards per seat, exposed trump, and the high
bidder’s contract. [999 Games](https://www.999games.nl/kaarten) documents
a related points-based variant. BuildPlay keeps its three- to five-seat
single deal, two- or three-trick contract, forced two-trick contract for
the first seat on all passes, compulsory suit and trump rules, and shared
defender win when the contract fails. The updated table makes legal cards
directly playable and shows contract progress, the last completed trick,
and the winning side.

### Maharajah and the Sepoys v2

Export [pinned v1](https://buildplay.fun/games/46b4c2a9-da65-4f03-8aff-6e73bc395a9b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`unit-tests.json` from the authoring package, `translations.json` without
synthesized English, and `rules.txt` for the English rules. Keep JavaScript line
endings and use sorted two-space UTF-8 JSON with final newlines. Apply
[maharajah-and-the-sepoys-v1.patch](maharajah-and-the-sepoys-v1.patch) with
`patch -p1` and retain the other import fields. Regenerate the checked-in
package with `python3 tools/build_archived_chess_family.py maharajah_and_the_sepoys`.

[BrainKing](https://brainking.com/en/GameRules?tp=21) and
[Falkener's 1892 account](https://www.rarebooksocietyofindia.org/book_archive/196174216674_10152096483196675.pdf#page=247)
describe the queen-or-knight Maharajah, checkmate, and pawns staying pawns.
BuildPlay starts White's Maharajah on h1, allows Black to castle, and uses
automatic draws. Repetition counts the position immediately after a double
pawn move because White has no pawn that could capture en passant
([FIDE article 9.2.3](https://handbook.fide.com/chapter/E012023)). The
board shows legal actions, the active side, check, the previous move and
the reason the match ended.

### Madrasi chess v2

Export [pinned v1](https://buildplay.fun/games/a5ac3d31-4b27-4108-8b9f-ec30eda2056e/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `unit-tests.json` from
the approved authoring examples and schemas. Use LF and one final newline.
Write JSON sorted with two-space indentation and unescaped Unicode. Apply
[madrasi-chess-v1.patch](madrasi-chess-v1.patch) with `patch -p1` and retain
the other authoring fields. The resulting package is
[madrasi_chess.json](../declarative/madrasi_chess.json).

The [WFCC bulletin](https://www.wfcc.ch/wp-content/uploads/WCCC-2018-Bulletin.pdf#page=161)
documents mutual paralysis, the king exemption and en passant. BuildPlay
uses that variant with automatic draws and a 160-turn cap. Following
[FIDE's repetition rule](https://handbook.fide.com/chapter/E012023), a
double pawn move affects position identity only if there is a legal
en passant reply. The board highlights the last move and check, marks
paralyzed pieces, shows legal actions, and explains the result.

### Dragon Castle v2

Export [pinned v1](https://buildplay.fun/games/ce19c3f8-dcc2-492a-9bb8-931560765995/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `unit-tests.json` from
the approved authoring examples and schemas. Write sorted two-space UTF-8 JSON
and end all exports with one LF. Apply [dragon-castle-v1.patch](dragon-castle-v1.patch)
with `patch -p1` and retain the other import fields. The generated package is
[dragon_castle.json](../declarative/dragon_castle.json).

[Horrible Guild](https://horribleguild.com/us/product/dragon-castle/) and the
[English CMON rulebook](https://cmon-files.s3.amazonaws.com/pdf/assets_item/resource/112/DRC001_Rulebook_website.pdf)
describe tile availability, consolidation, Shrines, equal turns and Dragon
objectives. This edition uses 116 tiles, the existing castle layout per player
count, and a random Spirit and Dragon for two to four players. Harmony checks
tile-stack symmetry and Shrine symmetry independently for each axis. Mirrored
Shrines must still be at matching heights. Faith requires enough reserve
Shrines after payment and places the additional Shrine in the same set. The
table distinguishes Special
tile faces, highlights legal picks and placements, and shows draft, round and
scoring feedback in a narrow layout with zoom controls.

### Pente v5

Export [pinned v4](https://buildplay.fun/games/7bdaddac-cea2-4b94-8d11-232a7c1ac998/versions/4)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules`. Use sorted two-space UTF-8 JSON and final newlines.
Apply [pente-v4.patch](pente-v4.patch) with `patch -p1`. Regenerate `ui.js`
by prefixing [pente_ui.js](../declarative/pente_ui.js) with `const WORDS = ...;`
using the revised English presentation strings as sorted JSON and a blank line.

BuildPlay uses the 19×19 tournament opening, pair captures, and wins by five or
more in a line or at least five pairs. The opening restrictions apply to Black's
first two placements, including in solo play. Black's total placements include
the stones White has captured. The board displays the opening restriction,
color and turn, both capture totals, the last placement and any winning line.
[Winning Moves rules](https://winning-moves.com/images/Pente_Rules_2022a.pdf)
· [Pente Net rules](https://www.pente.net/instructions.html)

### SOS (6×6) v2

Export [pinned v1](https://buildplay.fun/games/ebd855dc-bb35-4002-a108-32bce42a8a9f/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json`
without synthesized English, `rules.txt`, and `ui-instructions.txt`.
Use sorted two-space UTF-8 JSON and final newlines. Apply
[sos-6-v1.patch](sos-6-v1.patch) with `patch -p1` and retain the other
authoring fields. The checked-in package is
[sos_6.json](../declarative/sos_6.json). Its embedded UI code prefixes
[sos_6_ui.js](../declarative/sos_6_ui.js) with `const WORDS = ...;`
using the English presentation strings as sorted JSON and a blank line.

[Sketchpad Arcade's 6×6 rules](https://www.sketchpadarcade.com/doodle-sos)
and [Cardfinity's scoring example](https://www.cardfinity.net/games/sos/)
document full-board play, a point per new line, and another turn after a
scoring move. This repair centers the legal tap areas, puts the letter
picker and instructions above the board, and distinguishes the latest
placement, newly scored lines and final result.

### Bagels v2

Export [pinned v1](https://buildplay.fun/games/a21b22bb-fc9d-462e-9201-6128c06e763c/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json`
without synthesized English, and `text.json` with the import fields
`description`, `rules`, `ui_instructions`, and `tutorial`. Write sorted
two-space UTF-8 JSON and end every file with one LF. Apply
[bagels-v1.patch](bagels-v1.patch) with `patch -p1` and retain the remaining
import fields. The [Bagels package](../declarative/bagels.json) embeds
[bagels_ui.js](../declarative/bagels_ui.js) after its sorted English `WORDS`
object.

The [Creative Computing listing](https://mirrors.apple2.org.za/ftp.apple.asimov.net/unsorted/Basic_Computer_Games_Microcomputer_Edition_1978_Creative_Computing.pdf#page=24)
defines Fermi, Pico and Bagels for a three-digit secret with distinct digits.
BuildPlay keeps its two- to four-player race for one code, with ten guesses
per player and a draw if nobody cracks it. The keypad makes legal digits
visible and the public history shows the latest clue first.

### Santorini v4

Export [pinned v3](https://buildplay.fun/games/cf74f047-f5e8-43ab-9cf8-308b373bf4b7/versions/3)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui_instructions.txt`. Use UTF-8, sorted two-space
JSON, and one final LF per file. Apply [santorini-v3.patch](santorini-v3.patch)
with `patch -p1`. The [resulting package](../declarative/santorini.json)
includes the [authored reducer](../declarative/santorini_ui.js) prefixed with
the English presentation strings.

The [Roxley rules](https://files.roxley.com/Santorini-Rulebook-Web-2016.08.14.pdf#page=1)
describe the base two-player game without God Powers. This version keeps
BuildPlay's alternating worker placement and solo opponent. The board
previews the move before building, including legal builds on the vacated
square. It shows actionable workers and squares, visible tower levels, and
whether a climb or a blocked opponent ended the match.

### Chomp v2

Export [pinned v1](https://buildplay.fun/games/31bf3f76-59dc-46af-a3ce-d18a2530968f/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, `rules.txt`, `ui-instructions.txt`, and `tutorial.json`.
Use LF endings, sorted two-space UTF-8 JSON, and final newlines. Apply
[chomp-v1.patch](chomp-v1.patch) with `patch -p1` and reassemble with the
other original import fields. Regenerate the checked-in presentation and
instructions with `python3 tools/build_archived_abstract_games.py chomp`.

BuildPlay uses Gale's rectangular Chomp on a fixed 5-row, 7-column bar
with poison at top left. The game awards the win when the last safe
bite leaves only the poison. The repair corrects the rules and tutorial,
identifies playable squares and the current seat, and shows the latest
bite on consecutive board updates and the reason for the normal finish.
[Gale's original rules](https://iremi.univ-reunion.fr/wp-content/uploads/2025/06/Gale2015.pdf#page=2)

### Rat-a-Tat Cat v3

Export [pinned v2](https://buildplay.fun/games/a28504d2-9cce-4958-ba2f-0ea2a7d9756c/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code` or
`assets`, `translations.json` without synthesized English, and
`unit-tests.json` from the authoring package. Use LF endings, sorted two-space
UTF-8 JSON and final newlines. Apply [rat-a-tat-cat-v2.patch](rat-a-tat-cat-v2.patch)
with `patch -p1` and reassemble with the original assets and other import fields.

[Gamewright's rules](https://gamewright.com/pdfs/Rules/RATC-Rules-Rev2020.pdf)
cover the low-score goal, discarded power cards, and each opponent's final
turn after a call. BuildPlay plays a single deal for two to six, keeps
remembered cards visible privately, offers one optional extra draw per power
card, and calls in place of drawing after the first circuit. The repair keeps
discarded powers out of the recycled deck, completes final turns after a late
call, and reports the outcome independently of the pot. The table groups
players' cards, names legal actions, and shows final scores beside the hands.

### Bizingo v2

Export [pinned v1](https://buildplay.fun/games/24919224-c6b7-4cba-be43-7a344d91037c/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`ui-instructions.txt` from `game_ui_rules`. Export `unit-tests.json` and
`translations.json` from the original authoring package, omitting synthesized
English from the translations. Use sorted two-space UTF-8 JSON and one trailing
newline per file. Apply [bizingo-v1.patch](bizingo-v1.patch) with `patch -p1`.
Regenerate the checked-in presentation with
`python3 tools/build_archived_chess_family.py bizingo`.

The [Digital Ludeme Project](https://ludii.games/details.php?keyword=Bizingo)
describes same-color moves, surround captures and the two-piece victory.
[Catamount Games](https://www.thegamecrafter.com/games/bizingo) confirms the
asymmetric arrangement and same-color movement. BuildPlay keeps its fixed
Light-first setup, self-capture convention and 400-move draw. The board shows
the two triangle colors, movable pieces, legal destinations, and the last move
and its captures in live play and replay.

### Vinci v2

Export [pinned v1](https://buildplay.fun/games/494ac5c9-39e4-46cf-ae23-89297f8f806d/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`rules.txt` from `game_logic_rules` and `ui-instructions.txt` from
`game_ui_rules`. Export `translations.json` without synthesized English
and `unit-tests.json` from the original authoring package. Use sorted
two-space UTF-8 JSON and put one final LF in each file. Preserve internal
line endings in the server source. Apply [vinci-v1.patch](vinci-v1.patch)
with `patch -p1`. The [authoring package](../declarative/vinci.json)
embeds the [map reducer](../declarative/vinci_ui.js) after its sorted
English `WORDS` object.

The [Descartes rules in Italian](https://www.goblins.net/files/downloads/Vinci_Regolamento.PDF)
describe province conquest, civilization traits and decline. BuildPlay's
short variant has two or three players, one action per turn, dice combat
and a fixed scoring round. The repair shows the legal routes on the map
and applies one casualty to the losing side. Surviving defenders from a
captured region return to reserve.

### Chess960 v2

Export [pinned v1](https://buildplay.fun/games/d79ef4ac-ee55-4e88-98fe-bcfb4a59efae/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code` or
`assets`, `translations.json` without synthesized English, and
`ui-instructions.txt` from `game_ui_rules`. Export `unit-tests.json` from
the original authoring package. Use sorted two-space UTF-8 JSON and one LF at
the end of each file. Apply [chess960-v1.patch](chess960-v1.patch) with
`patch -p1` and reassemble with the original assets and other import fields.
Regenerate the embedded code with
`python3 tools/build_archived_chess_family.py chess960`.

[FIDE's Chess960 guidelines](https://arbiters.fide.com/wp-content/uploads/Publications/Manual/ARBManual2022.pdf#page=64)
cover the randomized opening and all four forms of castling. BuildPlay keeps
its 300-half-move limit. Select the king and then the marked rook to castle.
An ordinary king step stays available when it shares the king's castling
destination. The board shows the active color, check, legal pieces and
destinations, the latest move, and the result.

### Indian Rummy v2

Export [pinned v1](https://buildplay.fun/games/ddf7a396-433e-4fec-92c0-e09e19b017e2/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and
`ui-instructions.txt`. Export `translations.json` from the authoring
package, excluding synthesized English. Use sorted, two-space UTF-8 JSON
and one trailing newline per file. Apply [indian-rummy-v1.patch](indian-rummy-v1.patch)
with `patch -p1`. Regenerate the checked-in presentation with
`python3 tools/build_archived_meld_projects.py indian_rummy`.

[Pagat's Paplu rules](https://www.pagat.com/rummy/indian.html) document the
draw and discard phases, wild-card indicator, two-sequence declaration
with a pure sequence, Hand Rummy and the void deal. BuildPlay keeps its
two-player, single-deal format and 80-point maximum. This repair corrects
the displayed suits, identifies legal draws and discards, adds declaration
feedback and auto-arrangement, and shows both hands and points at the end.

### Wordle v3

Export [pinned v2](https://buildplay.fun/games/76a30abd-00f7-4deb-8881-06b6fc6e5e29/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `rules.txt` from
`game_logic_rules`. Preserve server line endings, end `ui.js` and
`rules.txt` with one LF, and write sorted two-space UTF-8 JSON with one
final LF. Apply [wordle-v2.patch](wordle-v2.patch) with `patch -p1`.

The [NYT and Hasbro rulebook](https://assets-us-01.kc-usercontent.com/500e0a65-283d-00ef-33b2-7f1f20488fe2/b116896e-a5e8-4bfe-97d4-f417e63c4bed/F83481021_INST_Wordle_NYT_F22_P1_FAR.pdf)
documents six tries, position feedback, and exact-match priority for
repeated letters. BuildPlay keeps its replayable, one- to four-player
race with shared clues and six guesses per seat. The repair gives shape
and dictionary errors separate feedback, prevents case conversion from
creating a different guess, and makes the current turn, newest clues,
matching symbols, and final word easier to see.

### Wa Shogi v2

Export [pinned v1](https://buildplay.fun/games/adc729ef-74f4-4257-a682-61297b924425/versions/1)
as `ui.js` and `presentation.json` without `ui_code` or `assets`.
Export `translations.json` without synthesized English. Use sorted,
two-space UTF-8 JSON and one final LF per file. Apply
[wa-shogi-v1.patch](wa-shogi-v1.patch) with `patch -p1` and reassemble the
package with the original assets. The [authoring package](../declarative/wa_shogi.json)
already includes the repair.

The [German Chu Shogi Association](https://www.chushogi.de/lsv/wa/lsv_wa.htm)
describes the 11×11 variant and the uncertainty around historical drops.
[WinBoard's variant author](https://hgm.nubati.net/ShogiVars.html) documents
a drops-enabled implementation. BuildPlay uses the modern drop variant
with safe kings, a three-rank promotion zone and its existing impasse and
fourfold repetition rules. The repair keeps legal choices visible, names
promotion and drop options, adds last-move notation, corrects White's
center-square animation, and shows a neutral heading for early endings.

### Grande Acedrex v2

Export [pinned v1](https://buildplay.fun/games/42ac312b-4777-4a33-84b3-9b34179ce735/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code` or
`assets`. Export `translations.json` without synthesized English. Preserve
server line endings, end `ui.js` with one LF, and write sorted two-space
UTF-8 JSON with one final LF. Apply
[grande-acedrex-v1.patch](grande-acedrex-v1.patch) with `patch -p1` and restore
the existing assets. The [authoring package](../declarative/grande_acedrex.json)
includes the repair.

[Cazaux's reconstruction and Golladay's translation](http://history.chess.free.fr/acedrex.htm)
describe the 12×12 setup and historical piece movements. BuildPlay uses
the diceless variant, single-step pawns, and its documented win and draw
conditions. The board shows whose turn it is, keeps the latest move visible,
and supports moving a selected piece with a tap or drag. The computer scores
moves using the promoted piece and any remaining king leap.

### Rithmomachy v2

Export [pinned v1](https://buildplay.fun/games/1e92320b-712d-4736-ae41-e72c1dabfd77/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`rules.txt` from `game_logic_rules`, and `ui-instructions.txt` from
`game_ui_rules`. Export `translations.json` without synthesized English
and `unit-tests.json` from the original authoring package. Use sorted
two-space UTF-8 JSON and one final LF in each file. Apply
[rithmomachy-v1.patch](rithmomachy-v1.patch) with `patch -p1`. The
[authoring package](../declarative/rithmomachy.json) includes the repair.
Regenerate its presentation with
`python3 tools/build_archived_strategy_boards.py rithmomachy`.

BuildPlay uses an 8×12 board, symmetric fifteen-piece armies, fixed leaping
strides, four capture methods, and short victories by captured value or count.
The [1563 Lever and Fulke rules](https://jducoeur.org/game-hist/fulke.html)
describe different forms of arithmetic capture and short victories by bodies
and goods. The [Durnil and Guardia rules proposal](https://doi.org/10.54104/em.v2i2.1470)
documents other historical setups and victory conditions. The repair keeps
BuildPlay's move and capture rules. It marks legal choices, shows both armies'
capture totals, and records the last move and captures for the board and replay.
The rules now document the existing win when the opposing army cannot move.

### Rithmomachy v3

Apply [rithmomachy-v2.patch](rithmomachy-v2.patch) to `ui.js` exported from
[pinned v2](https://buildplay.fun/games/1e92320b-712d-4736-ae41-e72c1dabfd77/versions/2).
It moves the last-turn readout below the bottom rank to clear the pieces on
the phone layout. The authoring package includes this spacing.

### Toads and Frogs v2

Export [pinned v1](https://buildplay.fun/games/34012599-c02b-4331-8f1c-b31e08c65e5b/versions/1)
as `ui.js`, `presentation.json` without `ui_code` or `assets`, and
`ui-instructions.txt` from `game_ui_rules`. Export `translations.json` without
synthesized English. Use sorted two-space UTF-8 JSON and one final LF in each
file. Apply [toads-and-frogs-v1.patch](toads-and-frogs-v1.patch) with `patch -p1`.
Regenerate the [authoring package](../declarative/toads_and_frogs.json) with
`python3 tools/build_archived_abstract_games.py toads_and_frogs`.

[Erickson's rules in Games of No Chance](https://doi.org/10.1017/9781009701839.023)
describe forward steps, optional hops over one opposing piece, and the loss
when a player has no move. BuildPlay uses eight cells and three pieces per
side, with toads moving first. The board centers its landing targets, shows
which side can move, supports taps and dragging, and explains blocked-side
wins.

### Three Kingdoms Chess v2

Export the UI JavaScript, its string table, and the stored translations
from [pinned v1](https://buildplay.fun/games/aa63f650-a676-45a3-8450-d826fd4b2236/versions/1)
as `ui.js`, `strings.json`, and `translations.json`. Remove synthesized
English from the translations export. Use LF and one final newline in each
file and sorted two-space UTF-8 JSON. Apply
[three-kingdoms-chess-v1.patch](three-kingdoms-chess-v1.patch) with `patch -p1`.
The [authoring package](../declarative/three_kingdoms_chess.json) includes the
updated turn prompts, persistent move and capture feedback, and end states.

### For the Queen v2

Export [pinned v1](https://buildplay.fun/games/3d04f4dc-2c38-4463-b872-6cb42e982832/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code` or
`assets`. Export `translations.json` without synthesized English. Preserve
the server line endings, use one final LF for the UI, and write sorted
two-space UTF-8 JSON with one final LF. Apply
[for-the-queen-v1.patch](for-the-queen-v1.patch) with `patch -p1`. The
[authoring package](../declarative/for_the_queen.json) includes the repair.

[Darrington Press](https://darringtonpress.com/forthequeen/) describes the
commercial storytelling game, and [Czech Games Edition](https://www.czechgames.com/games/thats-a-question)
documents a comparable either-or guessing game. BuildPlay keeps its own
2–4-player variant with two rounds per subject and one point per correct
guess or per miss for the subject. The board shows the answering and guessing
turns, exposes both choices together, and reveals the answer and round
points. The outcome names all players sharing first place.

### Age of Steam v2

Export [pinned v1](https://buildplay.fun/games/8f17c01a-5462-4f18-842f-0e7cf1911310/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code` or `assets`,
`translations.json` without synthesized English, `tutorial.json` with
`text` and `html`, and `ui-instructions.txt` from `game_ui_rules`. Export
`unit_tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/6b89691830f239958bf79924696a71379503c349/games/declarative/age_of_steam.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[age-of-steam-v1.patch](age-of-steam-v1.patch) with `patch -p1`. The
[authoring package](../declarative/age_of_steam.json) includes the resulting
board, rules, approved examples and translations.
### Col v2

Export [pinned v1](https://buildplay.fun/games/fbfd1e1f-5f6a-493c-86e8-0c6606602a79/versions/1)
as `ui.js`, `presentation.json` without `ui_code` or `assets`, and
`ui-instructions.txt` from `game_ui_rules`. Export `translations.json` without
synthesized English. Use sorted two-space UTF-8 JSON and one final LF in each
file. Apply [col-v1.patch](col-v1.patch) with `patch -p1`. Regenerate the
[authoring package](../declarative/col.json) with
`python3 tools/build_archived_abstract_games.py col`.

[Winning Ways for Your Mathematical Plays](https://www.cs.cmu.edu/afs/cs/academic/class/15859-s05/www/lecture-notes/WinningWays2.pdf#page=19)
describes Colin Vout's coloring game. BuildPlay uses a 5×5 square map with
edge adjacency and Blue opening. The board centers its tap areas, marks legal
and blocked squares, shows the latest placement when history is available, and
explains the loss when a player runs out of legal squares.

### For the Queen v3

Export `ui.js` from [pinned v2](https://buildplay.fun/games/3d04f4dc-2c38-4463-b872-6cb42e982832/versions/2)
with LF and one final newline. Apply
[for-the-queen-v2.patch](for-the-queen-v2.patch) with `patch -p1`.
Score totals and round points have their own columns so long names cannot
displace them.


### Twixt v2

Export [pinned v1](https://buildplay.fun/games/bbca21aa-9bf6-4a52-afc3-5d994a822f3b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code` or `assets`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Preserve the server line endings. Use sorted two-space
UTF-8 JSON and one final LF for the UI, JSON, and instructions. Apply
[twixt-v1.patch](twixt-v1.patch) with `patch -p1`. The
[authoring package](../declarative/twixt.json) also updates the existing
view schema and examples to include the latest peg.

The [Kosmos rulebook](https://www.spiele4us.de/wp-content/uploads/2022/10/twixt-kosmos-gebraucht-g002402890.pdf#page=2)
documents the goal edges, knight's-move bridges, crossing prohibition, opening
swap, and bridge removal. BuildPlay uses a 12×12 board with automatic permanent
bridges, fixed sides, and an 80-move draw. The board highlights available holes,
marks the latest peg, and traces the winning connection.

### Bottom of the 9th v2

Export [pinned v1](https://buildplay.fun/games/b8f396d8-4442-4303-af93-c37cd29138d7/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `rules.txt` and `ui_instructions.txt` from
`game_logic_rules` and `game_ui_rules`. Use sorted two-space UTF-8 JSON and one
final LF per file. Apply [bottom-of-the-9th-v1.patch](bottom-of-the-9th-v1.patch)
with `patch -p1`. The [authoring package](../declarative/bottom_of_the_9th.json)
includes the same fields.

The [Dice Hate Me Games rulebook](https://cs.uwaterloo.ca/~dtompkin/archive/dtlib/base/Bottom%20of%20the%209th.pdf)
documents a pitcher-versus-batter game. BuildPlay uses a two-player variant with
six alternating plays per player and fixed scoring odds. The board shows the
active player, each play's odds and reward, remaining plays, scores, and who
scored or missed. Equal scores after twelve plays produce a draw.

### 6-Card Golf (two players) v2

Export [pinned v1](https://buildplay.fun/games/1d267c80-a9ef-4751-9083-627dfb690314/versions/1)
as `server.js`, `ui.js`, `rules.txt` from `game_logic_rules`, and
`presentation.json` without `ui_code` or `assets`. Export
`translations.json` without synthesized English and `tutorial.json` with
`text` and `html` from `tutorial_text` and `tutorial_html`. Preserve the
server line endings. Use sorted two-space UTF-8 JSON and one final LF for
the JSON, UI and rules exports. Apply
[6-card-golf-duel-v1.patch](6-card-golf-duel-v1.patch) with `patch -p1`.
The [authoring package](../declarative/six_card_golf_duel.json) includes the
repair.

[Bicycle](https://bicyclecards.com/how-to-play/six-card-golf/) documents the
deal and scoring. [Pagat](https://www.pagat.com/draw/golf.html#six) documents
the discard-to-reveal and final-turn variants. This release keeps the
two-player, single-hole format with public draws. It reports tied scores as
a draw, recycles the stock only on a stock draw, and shows legal actions,
the last move, the final turn, and column scores on a more compact table.

### Ultimate Mastermind v2

Export [pinned v1](https://buildplay.fun/games/6a6c8733-aded-4a8f-96fd-1b31b81e99cc/versions/1)
as `ui.js`, `server.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `tutorial.json` with its HTML
and text, and `rules.txt` and `ui_instructions.txt` from `game_logic_rules` and
`game_ui_rules`. Use sorted two-space UTF-8 JSON and one final LF per file.
Apply [ultimate-mastermind-v1.patch](ultimate-mastermind-v1.patch) with
`patch -p1`. The [authoring package](../declarative/ultimate_mastermind.json)
includes the same fields.

The [Pressman rulebook](https://www.exodusbooks.com/Samples/Games/44824Sample.pdf)
uses five positions and eight colors. BuildPlay keeps its six-position shared-code
race for one to four players. The board puts the draft above the history, shows
the two feedback counts on every row, and reveals the solution at the end.
Opening computer and random moves skip all six draws used to generate the code
because setup and the first move share a seed.

### Elfer Raus v2

Export [pinned v1](https://buildplay.fun/games/5f5c054b-3c99-44f9-849a-1846cb302717/versions/1)
as `ui.js`, `server.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `tutorial.json` with its HTML
and text, and `rules.txt` and `ui_instructions.txt` from `game_logic_rules`
and `game_ui_rules`. Export `unit_tests.json` from the authored v1 package at
`1b52bf1f372c74695ae459ab813908d29967e9da`. Use sorted two-space UTF-8 JSON
and one final LF per file. Apply [elfer-raus-v1.patch](elfer-raus-v1.patch)
with `patch -p1 --fuzz=0`. The [authoring package](../declarative/elfer_raus.json)
includes the same changes.

The [Ravensburger rulebook](https://product-files.ravensburger.cloud/manuals/663212.pdf#page=3)
sets the first 11 by color priority. BuildPlay keeps its two-player 80-card
variant with mandatory 11s, optional draws after the opening card, continued
play on the opening turn, and one-round blocked scoring. The first move is
now the priority 11. A player who has yet to play must play a fitting card
if the stock is empty. The compact table keeps playable cards on the first
hand page and shows the next number slots, last action, and result.

### Fox and Geese v2

Export [pinned v1](https://buildplay.fun/games/06736506-1278-4f3f-9d40-b87473b726f9/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/e3b286d/games/declarative/fox_and_geese.json).
Sort JSON keys and use two-space UTF-8 indentation and a final LF per file.
Apply [fox-and-geese-v1.patch](fox-and-geese-v1.patch) with `patch -p1`.
The [current authoring package](../declarative/fox_and_geese.json) embeds
the board graph and localization table before the
[game UI source](../declarative/fox_and_geese_ui.js).

The [Historic Arkansas Museum rules](https://www.arkansasheritage.com/docs/default-source/historic-arkansas-museum-documents/family-learning-resources/fox-and-geese18e7c9cc-62de-4e86-87ab-9d4004fffe88.pdf#page=2)
use a 33-point cross with one fox and thirteen geese, steps along the marked
lines, and captures by jumping. [Masters Traditional Games](https://www.mastersofgames.com/rules/fox-geese-rules.htm)
documents geese opening and variation in flock size and movement.
BuildPlay uses central diagonals, steps in either direction, one optional
jump per fox turn, an immediate win at nine captures or when the opposing
side is blocked, and a 60-move limit with a five-capture threshold.

Both segments of a jump now follow board lines. Positional endings take
precedence over the limit tally. The board highlights legal pieces and
landing points, distinguishes jumps, and shows the previous move and result.

### Biriba v3

Export [pinned v2](https://buildplay.fun/games/0724bf6d-aa80-4dcb-a94d-c1492c9476c4/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`.
Export `unit_tests.json` from the v1 authoring package and apply
[`biriba-v1-rules.patch`](biriba-v1-rules.patch) to that file to reconstruct
the v2 examples. Use sorted two-space UTF-8 JSON and a trailing LF for each
file. Apply [`biriba-v2.patch`](biriba-v2.patch) with `patch -p1`.
The [current authoring package](../declarative/biriba.json) embeds the
localization table before the [game UI source](../declarative/biriba_ui.js).

BuildPlay retains its two-player, single-deal variant, including full-pile
pickup, the 11-card reserve without a prerequisite biriba, and draws when
the empty stock is chosen or the deal reaches 100 actions. The last hand
can only be emptied with a seven-card meld. The table shows phase, legal
draw and card actions, pile counts, public move feedback, and the result.
[Pagat](https://www.pagat.com/rummy/biriba.html) and
[Jawaker](https://blog.jawaker.com/en/biriba-rules-en/) describe the base
rules and variants.

### Geography Trivia v2

Export [pinned v1](https://buildplay.fun/games/46839398-11eb-4117-a20e-5e5e47913945/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without English, and `ui_instructions.txt` from
`game_ui_rules`. Use sorted, two-space UTF-8 JSON and a final LF in each
file. Apply [geography-trivia-v1.patch](geography-trivia-v1.patch) with
`patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/geography_trivia.json) from its
[quiz reducer](../declarative/geography_trivia_ui.js) with
`python3 tools/build_archived_quiz_games.py geography_trivia`.

BuildPlay uses its own 2–4-player format with eight English questions per
player, 10 points per correct answer and a draw for tied leaders. The compact
board names the active player, keeps the correct answer separate from the
submitted text, and shows final standings. The Australia question now
specifies the red kangaroo, since tree-kangaroos also live in New Guinea.
The Egypt question asks about most of the country, since the Isthmus of
Suez connects Africa and Asia. [Australian Museum](https://australian.museum/learn/animals/mammals/red-kangaroo/)
· [National Geographic Society](https://education.nationalgeographic.org/resource/Continent/8th-grade/)

### General Knowledge Trivia v2

Export [pinned v1](https://buildplay.fun/games/4e834f75-b1ec-4838-b1c8-95617489d246/versions/1)
as `server.js`, `ui.js`, `presentation.json` with the remaining
declarative UI fields, `translations.json` without synthesized English,
and `ui_instructions.txt` from `game_ui_rules`. Export `unit_tests.json`
from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/41faea5/games/declarative/general_knowledge_trivia.json).
Use sorted two-space UTF-8 JSON and a trailing LF in each file. Apply
[general-knowledge-trivia-v1.patch](general-knowledge-trivia-v1.patch)
with `patch -p1`. Regenerate the
[authoring package](../declarative/general_knowledge_trivia.json) with
`python3 tools/build_archived_quiz_games.py general_knowledge_trivia`.

BuildPlay uses rotating individual turns, eight English questions per
player, ten points per correct answer and a draw at a tied high score.
[University Games' Pub Trivia rules](https://fgbradleys.com/wp-content/uploads/rules/PubTrivia-rules.pdf)
describe written answers, per-answer scoring and a high-score objective.
The updated quiz clarifies the caterpillar and boiling-water questions and
accepts customary Celsius notation. The board gives more room to the
question, highlights the active player and keeps the human's answer
feedback visible after computer turns.

### Science Trivia v2

Export [pinned v1](https://buildplay.fun/games/4c5810f5-62ce-45c6-b197-d67f62b47875/versions/1)
as `server.js`, `ui.js`, `presentation.json` with the remaining portable
UI fields, `translations.json` without synthesized English, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8
JSON and a trailing LF in each file. Apply
[science-trivia-v1.patch](science-trivia-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/science_trivia.json) with
`python3 tools/build_archived_quiz_games.py science_trivia`.

The BuildPlay variant uses individual turns for 2–4 players, eight English
questions each, ten points per correct answer, and a draw for tied high scores.
The compact quiz board names the acting player in pass-and-play, shows
answer feedback and the top score, and keeps the human's feedback visible
after computer turns. The pupil question asks for the opening itself, and
the temperature questions accept customary unit notation.
[University Games' written-answer format](https://fgbradleys.com/wp-content/uploads/rules/PubTrivia-rules.pdf)
· [National Eye Institute](https://www.nei.nih.gov/learn-about-eye-health/healthy-vision/how-eyes-work)
· [USGS water properties](https://pubs.usgs.gov/gip/219/gip219.pdf)

### Sueca v2

Export [pinned v1](https://buildplay.fun/games/8661849e-934e-4325-ba7f-64f4e8a008e8/versions/1)
as `ui.js`, `presentation.json` with the remaining declarative UI fields,
`translations.json` without synthesized English, and `ui_instructions.txt` from
`game_ui_rules`. Use sorted two-space UTF-8 JSON and a trailing LF in each
file. Apply [sueca-v1.patch](sueca-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/sueca.json) embeds the
[table reducer](../declarative/sueca_ui.js) after its English strings.

BuildPlay uses opposite partnerships, a 40-card deck, the dealer’s last
card as trump, and a four-game-point target. A 60–60 deal awards no points.
A sweep of all ten tricks ends the match. The table gives each legal card
a centered tap zone and shows team scores, the led suit, and the last trick
and deal results. [Azambuja tournament rules](https://www.cm-azambuja.pt/images/pdfs/Desporto/2025/Regulamento%20Sueca%202025%20concelhio.pdf)
· [Suecaria rules](https://suecaria.com/sueca/regras)

### The Resistance v2

Export [pinned v1](https://buildplay.fun/games/7f848a02-a886-4ef1-924d-b36d15595ce6/versions/1)
as `server.js`, `ui.js`, `presentation.json` with the remaining declarative UI
fields, `translations.json` without synthesized English, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON
and one final LF per file. Apply [the-resistance-v1.patch](the-resistance-v1.patch)
with `patch -p1`. Regenerate the [authoring package](../declarative/the_resistance.json)
with `python3 tools/build_archived_roles.py the_resistance`.

The [publisher's rulebook](https://cdn.1j1ju.com/medias/1e/da/43-the-resistance-rulebook.pdf)
reveals the team ballots together. BuildPlay keeps its four-player format
with one Spy, mission team sizes of 2, 2, 3, 3 and 3, and a mission loss
after five rejected teams. The board shows phase and turn, the current team
and legal picks, revealed ballots, anonymous mission results, and the winner.

For v3, export `ui.js` from [pinned v2](https://buildplay.fun/games/7f848a02-a886-4ef1-924d-b36d15595ce6/versions/2)
and apply [the-resistance-v2.patch](the-resistance-v2.patch) with `patch -p1`.
Mission markers and unavailable seats are read-only. The ballot breakdown
stays visible when the fifth rejected team ends a mission.

### Spit v3

Export [pinned v2](https://buildplay.fun/games/ba65fa18-7c2d-4795-b3ef-2fb7e1f3386e/versions/2)
as `server.js`, `ui.js`, `presentation.json` with the rest of the
declarative presentation, `translations.json` without synthesized English,
and `ui_instructions.txt` from `game_ui_rules`. Export `unit_tests.json`
from the [v2 authoring package](https://github.com/yoav-zibin/course/blob/f8b8125/games/declarative/spit.json).
Use sorted two-space UTF-8 JSON and a trailing LF in each file.
Apply [spit-v2.patch](spit-v2.patch) with `patch -p1 --fuzz=0`.
Rebuild the presentation in the [authoring package](../declarative/spit.json)
with `python3 tools/build_archived_fast_cards.py spit`.

[Pagat's Spit rules](https://www.pagat.com/patience/spit.html) describe the
five stockpiles, two center piles and king–ace–two rank sequence.
[Bicycle's rules](https://bicyclecards.com/how-to-play/spit) describe a
simultaneous four-card layout variant. BuildPlay plays one deal with runs of up
to three cards. Two consecutive passes turn up new center cards while reserves
remain. If neither player can play and reserves are empty, fewer cards in the
five stockpiles wins, with a draw on equal counts. The table labels the active
player and legal actions, shows plays and passes in the board history, and
explains why the match ended.

### Here I Stand v2

Export [pinned v1](https://buildplay.fun/games/81785c0f-4870-4d30-b900-ab6101009b5d/versions/1)
as `server.js`, `ui.js`, `presentation.json` with the rest of the presentation,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`.
Export `unit_tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/here_i_stand.json). Use sorted two-space
UTF-8 JSON, normalize server code to LF, and use a single trailing LF in each
file. Apply [here-i-stand-v1.patch](here-i-stand-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/here_i_stand.json) embeds the
[map reducer](../declarative/here_i_stand_ui.js) after its English strings.

BuildPlay uses a simplified area-control variant for 2–4 players. Each
player starts with six reserve units and takes eight actions on an eight-region
map. Combat uses one die per side and a defensive bonus, with ties favoring
the defender. Only the losing side loses a unit. Surviving defenders return to
reserve after a capture. The map shows legal routes, turn and combat feedback,
and final standings. [GMT Games' full rules](https://gmtwebsiteassets.s3.us-west-2.amazonaws.com/nnhis/HIS_RULES_2023-Final.pdf)
describe the publisher's card-driven campaign and power-specific victory rules.

### Bauernskat v2

Export [pinned v1](https://buildplay.fun/games/34dda150-9231-4d6d-b534-a4b97e05d07b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Use LF line endings, one trailing LF per file, and sorted
two-space UTF-8 JSON. Apply [bauernskat-v1.patch](bauernskat-v1.patch)
with `patch -p1 --fuzz=0`. The [authoring package](../declarative/bauernskat.json)
embeds the [reducer](../declarative/bauernskat_ui.js) after its English strings.

[Spiele Palast's Officers' Skat rules](https://www.skat-palast.de/offiziersskat/)
describe the staged deal, jack order, trump and follow-suit rules.
BuildPlay alternates declarers across two deals, awards a 60–60 deal to the
defender, and uses 2, 3, or 4 game points per deal. The board enlarges card
targets, shows when to follow suit or trump, distinguishes game points from card
points, and retains the last trick at the start of the second deal.

### Spellbinder v2

Export [pinned v1](https://buildplay.fun/games/8c060385-1b74-4865-a152-4e2b5ae49f09/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
English, `rules.txt` from `game_logic_rules`, and `ui_instructions.txt` from
`game_ui_rules`. Use sorted two-space UTF-8 JSON and one trailing LF per file.
Apply [spellbinder-v1.patch](spellbinder-v1.patch) with `patch -p1 --fuzz=0`.
Rebuild the [authoring package](../declarative/spellbinder.json) with
`python3 tools/build_archived_table_sheets.py spellbinder`.

BuildPlay's short duel starts both wizards at six health and ends at zero
health or after 16 rounds. Its two-palm Shield blocks all incoming damage.
The board explains gesture selection, reveals the spells and damage for
each wizard, and shows whether a knockout or the round limit decided the duel.
[Richard Bartle's notes](https://mud.co.uk/richard/spellbnd.htm) link to the
[original Waving Hands rules](https://www.andrew.cmu.edu/user/gc00/reviews/spellcaster.html).

### Relay Nine v3

Export [pinned v2](https://buildplay.fun/games/836a86a7-2896-44c4-96fb-786d56bb9f73/versions/2)
as verbatim `server.js` and `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules` with a trailing LF. Export `unit_tests.json` from the
[v2 authoring package](https://github.com/yoav-zibin/course/blob/5550c38/games/declarative/relay_nine.json).
Write JSON as sorted two-space UTF-8 with a trailing LF. Apply
[relay-nine-v2.patch](relay-nine-v2.patch) with `patch -p1 --fuzz=0`.
Rebuild the [authoring package](../declarative/relay_nine.json) with
`python3 games/mobile_rewrites/build.py relay_nine`.

Relay Nine is BuildPlay's original turn-based cooperative game for two or
three crew members. Each crew member acts once per wave. The crew wins by
surviving nine waves. The lane display shows charges and uncovered threats
next to the legal actions. The board reports the latest action, wave damage,
and the crew's result. A destroyed ship ends at zero hull with no further
threats shown. The catalog's legacy search alias points to
[Space Alert](https://www.czechgames.com/games/space-alert), Czech Games
Edition's real-time cooperative game.

### Super Mastermind v2

Export [pinned v1](https://buildplay.fun/games/c98a34bf-f725-469d-afc3-7f53ea7b7a79/versions/1)
as `server.js` and `ui.js` verbatim. Export the remaining declarative
presentation as `presentation.json`, translations without synthesized English as
`translations.json`, and the published tutorial HTML and text as `html` and
`text` in `tutorial.json`. Use sorted two-space UTF-8 JSON and a trailing LF.
Export `game_logic_rules` as `rules.txt` and `game_ui_rules` as
`ui_instructions.txt`, each with a trailing LF. Apply
[super-mastermind-v1.patch](super-mastermind-v1.patch) with
`patch -p1 --fuzz=0`. The [authoring package](../declarative/super_mastermind.json)
embeds the [board reducer](../declarative/super_mastermind_ui.js) after its English strings.

BuildPlay uses one shared hidden code with five pegs, eight colors, repeats,
and twelve guesses per seat. The first player to solve it wins. Exhaustion is
a loss in solo play and a draw with multiple players. The board makes
submission explicit, shows the two kinds of feedback beside each guess, and
reveals the code and result at the end. Opening generated guesses skip all
five setup draws when the host reuses the setup seed.
[Parker's printed Super Master Mind rules](https://www.ludism.fr/regles_files/fr/Super_Master_Mind_-_R%C3%A8gle_de_jeu_%28Parker_1975%29.pdf#page=1)
describe the original codemaker and codebreaker format.

### Four Card Poker v3

Export [pinned v2](https://buildplay.fun/games/b0dd0074-39e4-43d5-8a01-43ff4e4ab469/versions/2)
as `server.js` and `ui.js` with LF line endings. Export the presentation without
`ui_code` or `assets` as `presentation.json`, the seven supplied translations
as `translations.json`, and the published `game_ui_rules` and tutorial in
`text.json` as `ui_instructions` and `tutorial: {html, text}`. Use sorted
two-space UTF-8 JSON with final newlines. Apply
[four-card-poker-v2.patch](four-card-poker-v2.patch) with `patch -p1 --fuzz=0`.
Use the original card assets and cover SVG, then use `examples.json` as
`unit_tests` and append the supporting images in `illustrations.json` after
the cover.

The [Scientific Games rules](https://external-helpfiles.ext.nyxop.net/us-pa/500348_en_us.html)
and [Pennsylvania Gaming Control Board rules](https://www.pacodeandbulletin.gov/secure/pacode/data/058/chapter641a/chap641atoc.html)
describe best-four ranking, the dealer's visible card, and settlement. BuildPlay
keeps five hands for two to six seats, 200 starting chips, a five-chip ante,
play wagers of five or fifteen chips, and ante bonuses without side wagers.
The table shows the active seat, wager costs, the player's best four, the
dealer's settled hand, and chip changes. The rules report a winner or draw
from the final standings, including in free matches.

### Bulls and Cows (Notebook) v2

Export [pinned v1](https://buildplay.fun/games/1640b2b8-6a0f-40e9-b0b3-1030ca1fd082/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `tutorial.json` with
`html` and `text`, `rules.txt` from `game_logic_rules`, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8
JSON and one trailing LF per file. Apply
[bulls-and-cows-notebook-v1.patch](bulls-and-cows-notebook-v1.patch) with
`patch -p1 --fuzz=0`. The [authoring package](../declarative/bulls_and_cows_notebook.json)
embeds the [notebook reducer](../declarative/bulls_and_cows_notebook_ui.js)
after its English strings.

The [two-player worksheet](https://www.bullsandcowsgame.com/printable-grid.pdf)
uses four different digits and ends on the first four-bull guess.
BuildPlay allows a leading zero, randomly picks the first guesser, and
allows repeated guesses without a guess limit. The keypad guides private
setup and guessing, and the notebook shows the latest clue and the outcome.
The first computer secret skips the draw that selected the first guesser
when the host reuses the opening seed.

### Wythoff’s Game v2

Export [pinned v1](https://buildplay.fun/games/fe48ade8-a476-44f4-9c2b-6895107f4331/versions/1)
as verbatim `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `ui_instructions.txt`
from `game_ui_rules` with a trailing LF and `tutorial.json` as
`{html, text}` from `tutorial_html` and `tutorial_text`. Write JSON as sorted
two-space UTF-8 with a trailing LF. Apply [wythoff-v1.patch](wythoff-v1.patch)
with `patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/wythoff.json) with
`python3 tools/build_archived_abstract_games.py wythoff`.

[Wythoff’s rules](https://doi.org/10.1017/9781108641999.003) allow a positive
removal from one pile or equal removals from both, with the last counter
winning. BuildPlay keeps its fixed 7-and-11 opening. The board centers tap
areas, labels moves with the direction and amount removed, identifies whose
turn it is, and reports the last removal and winner.

### Clue Jr. v3

Export [Clue Jr. v2][clue-jr-v2-casebook] as `ui.js`, `presentation.json`
(the rest of `declarative_ui`), `server.js`, `translations.json` (omit the
synthesized English entry), and `ui_instructions.txt`. Use the previous
`games/declarative/clue_jr.json` for `unit_tests.json`. Write sorted
two-space UTF-8 JSON and one trailing newline per file. Apply
[clue-jr-v2-casebook.patch](clue-jr-v2-casebook.patch) with `patch -p1`.
The updated package keeps the BuildPlay snack mystery. It names the rooms,
marks private clues, explains accusations, records the public result of the
last turn, and reveals the solution when the case ends.

[clue-jr-v2-casebook]: https://buildplay.fun/games/9e450462-0dff-4a1e-b8e2-287957c79fed/versions/2

### Crazy Eights (Two Players) v2

Export [pinned v1](https://buildplay.fun/games/7fbf24a0-28c2-4d89-bd69-97559ef51088/versions/1)
as verbatim `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use sorted two-space
UTF-8 JSON and a trailing LF. Apply
[crazy-eights-two-player-v1.patch](crazy-eights-two-player-v1.patch) with
`patch -p1 --fuzz=0`. Rebuild the [authoring package](../declarative/crazy_eights_two_player.json)
with `python3 tools/build_archived_shedding.py crazy_eights_two_player`.

[Bicycle's rules](https://bicyclecards.com/how-to-play/crazy-eights/)
describe the suit and rank matches and wild eights. [Pagat](https://www.pagat.com/eights/crazy8s.html)
documents eight-card deals, optional draws, and how to recycle the stock.
BuildPlay keeps an eight-card deal, the starter's printed suit, a one-card
draw that ends the turn, and a blocked result based on hand size. The board
labels the current player, eligible cards and suit choices, shows the last
action, and explains blocked results.

### Clue Jr. v4

Export [Clue Jr. v3](https://buildplay.fun/games/9e450462-0dff-4a1e-b8e2-287957c79fed/versions/3)
as `ui.js` and apply [clue-jr-v3-piece-actions.patch](clue-jr-v3-piece-actions.patch)
with `patch -p1`. Pawns, the house route and notebook artwork have no actions
of their own. The scene's labeled notebook targets and buttons handle input.

### Barbu v3

Export [pinned v2](https://buildplay.fun/games/78dcc436-11c4-4d49-8c30-3a4e7d7d13c0/versions/2)
as `server.js` and `ui.js` with LF line endings. Export the remaining
presentation without its assets as `presentation.json`, the seven supplied
translations as `translations.json`, the stored examples and schemas as
`unit_tests.json`, and the published UI instructions as `ui_instructions.txt`.
Write sorted two-space UTF-8 JSON with trailing newlines. Apply
[barbu-v2.patch](barbu-v2.patch) with `patch -p1 --fuzz=0`, then restore the
original card artwork to the patched presentation.

[Ducale's Barbu rules](https://bk.jeux-ducale.fr/app/uploads/2022/06/cartes-a-jouer-Ducale-regle-jeu-barbu.pdf)
describe a seven-deal version. [Pagat](https://www.pagat.com/compendium/barbu.html)
documents the seven trick-taking and layout contracts, including passing
when no card fits the layout. BuildPlay uses four seats, seven deals with
rotating dealers, one play of each contract, no doubling, a jack-start
layout, and low-score scoring. The repair skips empty hands after a layout
pass, reports the final result independently of stakes, and shows the
current contract, legal cards, trick winner, and deal score changes on a
compact table.

### Libertalia v2

Export [pinned v1](https://buildplay.fun/games/db0db947-6947-4e8c-a6bb-3f9060ec469a/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json`
without synthesized English, `rules.txt` from `game_logic_rules`, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON
and a final LF on every file. Apply [libertalia-v1.patch](libertalia-v1.patch)
with `patch -p1 --fuzz=0`. The
[authoring package](../declarative/libertalia.json) embeds the English strings
followed by the [board reducer](../declarative/libertalia_ui.js).

The [Marabunta rulebook](https://cdn.1j1ju.com/medias/b7/66/2e-libertalia-rulebook.pdf)
describes ranked character cards and loot across three campaigns. BuildPlay
uses its existing five-round worker-placement variant for two to four
players. The board keeps resources, actions and scores on one page, marks
occupied and unaffordable spots, and shows the latest action and final totals.
The rules now explicitly state that Build and Trade each accept one worker
per round.

### Barbu v4

Apply [barbu-v3-piece-actions.patch](barbu-v3-piece-actions.patch) to the
`ui.js` from [pinned v3](https://buildplay.fun/games/78dcc436-11c4-4d49-8c30-3a4e7d7d13c0/versions/3)
with `patch -p1 --fuzz=0`. Only the scene's card-play targets handle input.
The artwork and seat markers explicitly declare no actions so they cannot
intercept a tap intended to play a card.

### Tarocchi v2

Export [pinned v1](https://buildplay.fun/games/b630a73a-a5b3-4ede-91a5-e1a13475eeb2/versions/1)
as verbatim `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Use sorted two-space UTF-8 JSON and a final LF. Apply
[tarocchi-v1.patch](tarocchi-v1.patch) with `patch -p1 --fuzz=0`. Rebuild
the checked-in package with `python3 tools/build_archived_trick_games.py tarocchi`.

The [Bedretto field account](https://www.tarotgame.org/tarotSupplement.pdf#page=8)
describes a related four-seat, 78-card game.
[The Piedicavallo field rules](https://www.pagat.com/tarot/piedicavallo.html)
describe a shorter deck, compulsory trumping and a retained Fool. BuildPlay
keeps its single deal with 19 cards per player, opposite partners, XXI high,
optional trumping when void, and the two-card stock awarded with the first
trick. The table now uses the rules engine's legal actions, shows the whole
hand, names the current player and last trick winner, and totals each team's
points in the half-point units used by the rules.

### Tarocchi v3

Apply [tarocchi-v2.patch](tarocchi-v2.patch) with `patch -p1 --fuzz=0` to
`server.js` from [pinned v2](https://buildplay.fun/games/b630a73a-a5b3-4ede-91a5-e1a13475eeb2/versions/2)
and `unit_tests.json` from the v2 authoring package. Use sorted, two-space
UTF-8 JSON and one final LF. The rules preserve the last completed trick
in state and the public view so the table can keep showing its cards and
winner. The existing ending example covers the added field.

### Coinche v2

Export [pinned v1](https://buildplay.fun/games/131bf90e-3707-408c-8a01-bbbba28a4701/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `server.js`, the seven
supplied translations in `translations.json`, and the stored examples and
schemas in `unit_tests.json`. Also export `description.txt`, `rules.txt`,
`ui_instructions.txt`, and `tutorial.json` with the tutorial text and HTML.
Use sorted two-space JSON, UTF-8, and a final LF on each file. Apply
[coinche-v1.patch](coinche-v1.patch) with `patch -p1 --fuzz=0`. The
[authoring package](../declarative/coinche.json) is rebuilt with
`python3 tools/build_archived_trick_games.py coinche`.

The [Fédération Française de Belote](https://www.ffbelote.org/regles-coinche/)
documents following suit, the partner-winning exception, and card values.
[Pagat](https://www.pagat.com/jass/coinche.html#variations) documents variation
in forced undertrumping. BuildPlay keeps the single four-player deal, one bid
or pass per seat, 80–160 contracts, the first-seat 80 contract after four
passes, and compulsory undertrumping against an opposing trump. The bidding
pair wins by reaching its target. The repair restores the partner-winning
exception and makes the teams, legal cards, last trick and contract result
visible on a narrower table.

### PanzerBlitz v2

Export [pinned v1](https://buildplay.fun/games/119c2e69-cc15-465e-8ff7-4b44052e8fa8/versions/1)
as `server.js` with CRLF converted to LF, and verbatim `ui.js`. Use
`presentation.json` for
`declarative_ui` without `ui_code`, `translations.json` without synthesized
English, `all_state_public.json` for the visibility flag, and
`ui_instructions.txt` for `game_ui_rules` with a final LF. Export
`unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/3f16fa35a86b6298493bf6737d5e7c3e27c413c8/games/declarative/panzerblitz.json).
Write sorted two-space UTF-8 JSON with a final LF. Apply
[panzerblitz-v1.patch](panzerblitz-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/panzerblitz.json) includes this repair,
with the [reducer](../declarative/panzerblitz_ui.js) after the inlined string table.

BuildPlay uses a two-player 4×4 tactics variant with strengths 3, 2 and 1,
one orthogonal step per turn and a 30-action limit. The board exposes legal
unit moves for touch and drag and reports combat results and remaining army
strength. All positions are public. Avalon Hill's original uses
[scenario maps and objectives](https://www.mocagh.org/ah/ah-80catalog-alt.pdf#page=10).

### Connect Four catalog entry v2

Export [v1 of this catalog entry](https://buildplay.fun/games/cc6d6f03-6648-4f23-afdd-175c4a0812ca/versions/1)
as `ui.js`, `server.js`, `presentation.json` without `ui_code`, the stored
`unit_tests.json`, `translations.json` without synthesized English, and
`rules.txt` and `ui_instructions.txt` from the published game text. Use sorted
two-space UTF-8 JSON and one final LF per file. Apply
[connect-four-catalog-v1.patch](connect-four-catalog-v1.patch) with
`patch -p1 --fuzz=0`.

BuildPlay uses the two-player, 7×6 drop game with seat one opening each match.
Numbered column controls show legal drops and their landing slots. Numbered
discs identify the players, and the board marks the last drop and winning
line. The rules report wins and draws independently of token payouts.
[Hasbro's classic rules](https://www.hasbro.com/common/instruct/ConnectFour.PDF)

### Azul: Stained Glass of Sintra v2

Export [pinned v1](https://buildplay.fun/games/8ec6ee12-8803-45b7-8a13-e040f7b1e8e4/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, the stored `unit_tests.json`,
and `ui_instructions.txt` from `game_ui_rules`. Write sorted two-space UTF-8
JSON and one final LF per file. Apply [sintra-v1.patch](sintra-v1.patch) with
`patch -p1 --fuzz=0`.

BuildPlay uses five factories at all player counts, a 120-pane bag,
single-color rows, immediate adjacency scoring and a capped floor penalty.
The [Next Move rulebook](https://cdn.svc.asmodee.net/production-nextmove/uploads/sites/4/2024/06/EN-Azul-Sintra-Rules_2024_compressed.pdf)
documents the publisher's glazier movement, patterned strips and palace
scoring. The BuildPlay board groups panes by color and symbol, shows the
available destinations with fit and overflow counts, and displays the last
draft and the ending scores. The rules return explicit wins and draws,
including in free matches.

### Azul: Stained Glass of Sintra v3

Export `server_code` from [pinned v2](https://buildplay.fun/games/8ec6ee12-8803-45b7-8a13-e040f7b1e8e4/versions/2)
as `server.js` and apply [the shuffle repair](sintra-v2-shuffle.patch) with
`patch -p1 --fuzz=0`. The tile bag uses the match random stream. Tile counts,
factory setup and round rules stay the same.

### Hackenbush (Green) v2

Export [pinned v1](https://buildplay.fun/games/feefeb75-ed42-4c50-a253-57875a54d5b2/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Use sorted two-space UTF-8 JSON and one final
newline per file. Apply [hackenbush-green-v1.patch](hackenbush-green-v1.patch)
with `patch -p1 --fuzz=0`. Regenerate the tracked package with
`python3 tools/build_archived_drawn_games.py hackenbush_green`.

Either player can cut any standing branch. Disconnected branches fall and the
last cut wins. The fixed 28-branch garden uses numbered cut markers and shows
which branches the most recent turn removed.
[Thomas S. Ferguson, Green Hackenbush](https://imath.nku.edu/course/files/impartialGamesFerguson.pdf#page=40)

### Star Count v2

Export [pinned v1](https://buildplay.fun/games/ef49f110-b884-46e5-ba99-6947b10bd290/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Use sorted two-space UTF-8 JSON and one final
LF per file. Apply [star-count-v1.patch](star-count-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the
[authoring package](../declarative/star_count.json) with
`python3 tools/build_archived_stars_games.py star_count`.

BuildPlay's solo counting game adds one star per move and wins at five.
The compact board names the action, distinguishes empty and collected stars by
shape and color, and reports whether the match ended before reaching the goal.

### Blue Moon City v2

Export [pinned v1](https://buildplay.fun/games/94c45ccc-cf02-4f86-aa42-4204936f9500/versions/1)
as verbatim `server.js` and `ui.js`, and export the remaining UI fields as
`presentation.json`. Export `rules.txt` and `ui_instructions.txt` from
`game_logic_rules` and `game_ui_rules` with a final newline. Export
`translations.json` without synthesized English and `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/b28341557fbeea7f2d6b1bdc05ac3df22c46ad6b/games/declarative/blue_moon_city.json).
Write JSON with sorted keys, two-space UTF-8 indentation and a final newline.
Apply [blue-moon-city-v1.patch](blue-moon-city-v1.patch) with
`patch -p1 --fuzz=0`.

BuildPlay uses area control for 2–4 players on a fixed six-region map.
Players deploy, attack, or pass once per round for eight rounds. The board
draws the map connections, highlights legal deployments and attack routes,
and shows combat totals, scores, and the result. Its rules explain the
existing combat losses and the defender's advantage and tie rule.
[CMON's tabletop game and rulebook](https://www.cmon.com/products/blue-moon-city/)
describe the reconstruction and offering mechanics of the original game.

### Basra v2

Export [pinned v1](https://buildplay.fun/games/6ac11aac-8f3e-4d6b-9c30-79e7ca8af95b/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json`
without synthesized English, and `ui_instructions.txt` from `game_ui_rules`.
Write sorted two-space UTF-8 JSON and one final LF per file. Apply
[basra-v1.patch](basra-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
[authoring package](../declarative/basra.json) with
`python3 tools/build_archived_pile_games.py basra`.

BuildPlay uses a single 52-card Egyptian deal for two players, with no
carryover of majority points. [Pagat](https://www.pagat.com/fishing/basra.html)
documents capture, sweep and scoring rules. [Jawaker](https://blog.jawaker.com/en/basra-rules-en/)
documents a two-player version with the same basic deal and capture pattern.
The compact board highlights eligible floor cards, distinguishes a sweep from
playing to an empty floor, and shows the latest play and the final scores.

### Medici v3

Export [pinned v1](https://buildplay.fun/games/4fb6e732-66c8-48ee-aa4e-e067380f6507/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `unit_tests.json`
from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/108b126a6898c77bb24a18f3b9dd452eb641cc0d/games/declarative/medici.json).
Use sorted two-space UTF-8 JSON and one trailing newline per file. Apply
[medici-v1.patch](medici-v1.patch) with `patch -p1 --fuzz=0` for v2, then
[medici-v2.patch](medici-v2.patch) for v3. The complete package is in
[medici.json](../declarative/medici.json).

BuildPlay supports three to six players, five cargo slots per ship, and three
days of once-around auctions. Seat order determines the first starter and
breaks ties for the lowest cash at the start of later days. The board shows the
leading bid, cargo and commodity standings, auction results, daily earnings,
and the final score. Commodity track bonuses begin at five purchases and cap
at seven. Cargo cards are read-only, with their commodity and value available
to assistive technology.
[Grail Games rulebook](https://bghub.org/r/medici.pdf) ·
[AMIGO rules in French](https://cdn.1j1ju.com/medias/5d/c3/4a-medici-regle.pdf)

### Dominion: Plunder v2

Export [pinned v1](https://buildplay.fun/games/4f166cfc-c08a-419d-9edb-270cbdda61ae/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export `rules.txt` and `ui_instructions.txt` from the published game text,
`translations.json` without synthesized English, and `unit_tests.json` from
the stored import package. Use sorted two-space UTF-8 JSON and one trailing
LF per file. Apply [dominion-plunder-v1.patch](dominion-plunder-v1.patch)
with `patch -p1 --fuzz=0`.

BuildPlay uses a fixed eight-pile supply for two to four seats, automatic
treasure, one purchase per turn, a custom Loot card worth three coins and one
victory point, and a 30-turn cap per player. Wharf draws two cards now and one
at the next turn's start. Played copies stay out of reshuffles until the end
of that next turn. The compact board marks legal purchases, groups matching
hand cards, and shows the last move, final scores, and the reason play ended.
[Rio Grande Games' Dominion rules](https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2nd.pdf) ·
[Plunder rules](https://www.riograndegames.com/wp-content/uploads/2022/08/DomPlunder.pdf) ·
[Seaside rules](https://www.riograndegames.com/wp-content/uploads/2022/01/Seaside2nd.pdf)

### Dominion: Plunder v3

Export [pinned v2](https://buildplay.fun/games/4f166cfc-c08a-419d-9edb-270cbdda61ae/versions/2)
using the same format and apply [dominion-plunder-v2.patch](dominion-plunder-v2.patch)
with `patch -p1 --fuzz=0`. The board gives the fourth score line room and
fits long card names and the French Wharf hint in their tiles.

### Circular Chess v2

Export [pinned v1](https://buildplay.fun/games/6db36315-8263-4e9c-85f2-410da698bb59/versions/1)
as verbatim `server.js` and `ui.js`, and the remaining UI fields as
`presentation.json`. Export `rules.txt` and `ui_instructions.txt` from the
published game text. Export `translations.json` without synthesized English
and `unit_tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/circular_chess.json).
Write JSON with sorted keys, two-space UTF-8 indentation and a final newline.
Apply [circular-chess-v1.patch](circular-chess-v1.patch) with
`patch -p1 --fuzz=0`. The updated import is [circular_chess.json](../declarative/circular_chess.json).

BuildPlay uses four rings, sixteen segments and one pawn front per side.
White promotes on j and Black on a. The board shows the active side,
legal selections, capture hints, check, the last move and the ending reason.
The rules engine lists each destination once when both paths around the ring
are open. [British Chess Variants Society](https://www.jsbeasley.co.uk/vchess/vc31.pdf#page=1) ·
[FIDE Laws of Chess](https://handbook.fide.com/chapter/e012023)

### Circular Chess v3

Export `ui.js` and `presentation.json` from
[pinned v2](https://buildplay.fun/games/6db36315-8263-4e9c-85f2-410da698bb59/versions/2)
as above. Apply [circular-chess-v2.patch](circular-chess-v2.patch) with
`patch -p1 --fuzz=0`. The highlighted move and capture markers are now the
artwork on full-size targets, so the web renderer exposes the same targets to
touch, mouse and keyboard controls.

### Circular Chess v4

Export the reducer and piece-type definitions from
[pinned v3](https://buildplay.fun/games/6db36315-8263-4e9c-85f2-410da698bb59/versions/3)
as `ui.js` and `piece_types.json`. Write the JSON using sorted keys, two-space
indentation and a final newline. Apply
[circular-chess-v3-promotion.patch](circular-chess-v3-promotion.patch) with
`patch -p1 --fuzz=0`. The four promotion choices appear in the center of the
ring and retain their accessible names and legal move payloads.

### Losing Chess v2

Export [pinned v1](https://buildplay.fun/games/ecfa722e-02ad-4990-b7d3-56ddb8fe0fe2/versions/1)
as `server.js` and `ui.js`, and export the remaining UI fields as
`presentation.json`. Export `rules.txt` and `ui_instructions.txt` from the
published game text, `translations.json` without synthesized English, and
`unit_tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/losing_chess.json).
Use sorted two-space UTF-8 JSON and a final LF. Apply
[losing-chess-v1.patch](losing-chess-v1.patch) with `patch -p1 --fuzz=0`.
The [complete updated import](../declarative/losing_chess.json) embeds the
reducer from [losing_chess_ui.js](../declarative/losing_chess_ui.js).

BuildPlay uses [Lichess-style Antichess](https://lichess.org/variant/antichess)
with a 300-half-move draw cap. The board marks eligible pieces and captures,
centers tap and drag destinations on the squares, names promotion choices,
and shows piece counts, the last move and the reason play ended.

### Ra v2

Export [pinned v1](https://buildplay.fun/games/bdfc9d98-a3a4-4869-b118-37fd0858c769/versions/1)
as verbatim `server.js` and `ui.js`, and export the remaining UI fields as
`presentation.json`. Export `rules.txt` and `ui_instructions.txt` from the
published game text, `translations.json` without synthesized English, and
`unit_tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/e3608e0ecbdc67b96c649df551ed006165614f16/games/declarative/ra.json).
Write sorted two-space UTF-8 JSON and a final LF. Apply
[ra-v1.patch](ra-v1.patch) with `patch -p1 --fuzz=0`. The updated
[authoring package](../declarative/ra.json) uses [ra_ui.js](../declarative/ra_ui.js).

BuildPlay seats two to four players and plays four lots per epoch over
three epochs. Each lot holds up to three tiles. Each player makes one
bid or passes, and the earliest bid breaks ties. The board shows the
leading bid, auction result, tile counts and epoch scoring. The rules
offer one bid action per distinct value while retaining duplicate disks.
[25th Century Games rules](https://bghub.org/r/ra.pdf) ·
[Asmodee rulebook](https://images-cdn.asmodee.us/filer_public/4b/69/4b694353-dfc0-47c1-aca1-68c18597145a/kn27_ra_rulebook_eng.pdf)

### Ra v3

Export `declarative_ui.ui_code` as `ui.js` from
[pinned v2](https://buildplay.fun/games/bdfc9d98-a3a4-4869-b118-37fd0858c769/versions/2)
and apply [ra-v2.patch](ra-v2.patch) with `patch -p1 --fuzz=0`. The score
rows include seat numbers so similar or shortened names remain distinct.

### Senterej v3

Export [pinned v2](https://buildplay.fun/games/5eb8db35-a0dc-44b3-9640-259e712f8941/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`ui_instructions.txt` from `game_ui_rules`, and `translations.json` without
synthesized English. Export `unit_tests.json` from the
[v2 authoring package](https://github.com/yoav-zibin/course/blob/e805defbdeb7322da815f3d1e85bd454ecded018/games/declarative/senterej.json).
Use sorted two-space UTF-8 JSON and one final newline per file. Apply
[senterej-v2.patch](senterej-v2.patch) with `patch -p1 --fuzz=0`.

The two-seat BuildPlay variant gives one side control during Wärära until
that side hands over or captures. The board labels the active side, marks
legal sources and destinations, and shows check and the reason the game
ended. Checkmate can end the opening, and promotion restarts the
seven-move count when the side next drops to one officer. Wins and draws
are explicit in free matches.
[Richard Pankhurst, History and Principles of Ethiopian Chess](https://senterej.com/about/) ·
[Senterej rules](https://senterej.com/rules/)

### Game of the Generals v3

Export [pinned v2](https://buildplay.fun/games/df189f8a-83ae-4e8a-9f2a-e1a396da504d/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`rules.txt` and `ui_instructions.txt` from the published text. Export
`translations.json` without synthesized English and `tutorial.json` and
`unit_tests.json` from the stored v2 authoring package. Normalize CRLF to LF
and use sorted two-space UTF-8 JSON with a final LF. Apply
[game-of-the-generals-v2.patch](game-of-the-generals-v2.patch) with
`patch -p1 --fuzz=0`.

BuildPlay randomly deploys 21 pieces per side on a nine-column, eight-row
board. One-square orthogonal moves and hidden-rank challenges follow
Salpakan's combat rules. The far-row flag must survive a reply if it can
be challenged. Blocked players lose, and the match has a 300-move cap.
The board marks legal sources, steps and challenges, shows whose turn it
is, and identifies the last move and reason the match ended. Settled moves
report a win or draw even in free matches.
[Salpakan rules](https://ggsalpakan.weebly.com/rules.html) ·
[KTH rules and variants](https://kth.diva-portal.org/smash/get/diva2%3A1795583/FULLTEXT01.pdf#page=22)

### Game of the Generals v4

Export [pinned v3](https://buildplay.fun/games/df189f8a-83ae-4e8a-9f2a-e1a396da504d/versions/3)
as `ui.js` and `presentation.json` without `ui_code`. Use sorted two-space
UTF-8 JSON with a final LF and apply
[game-of-the-generals-v3.patch](game-of-the-generals-v3.patch) with
`patch -p1 --fuzz=0`. Decorative tiles and tokens are inert so the legal
targets receive mouse, touch, and keyboard input. Darker markings keep
selectable pieces and challenges legible on both board colors.

### Petteia v2

Export [pinned v1](https://buildplay.fun/games/f5fd96e8-ff0b-4851-b5f1-d3a1fa00f724/versions/1)
as verbatim `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use sorted two-space UTF-8
JSON with a final LF. Apply [petteia-v1.patch](petteia-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the [authoring package](../declarative/petteia.json)
with `python3 tools/build_archived_abstract_games.py petteia`.

The two-seat BuildPlay reconstruction uses eight pieces per side on an 8×8
board. The board centers each tap target, marks legal stones and destinations,
and shows coordinates, pieces left, and the win or draw reason.
[Pollux 9.98](https://www.cambridge.org/core/journals/classical-quarterly/article/boardgame-analogies-in-the-stele-of-moschion/47A9C906614CE216D32D37E236017287) ·
[NESTORGAMES rulebook](https://www.nestorgames.com/rulebooks/PETTEIA_EN.pdf)

### Judkins shogi v2

Export [pinned v1](https://buildplay.fun/games/7b88a8af-a4a7-4fe4-9a81-5bbd5fa91cef/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui_instructions.txt` from `game_ui_rules`.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[judkins-shogi-v1.patch](judkins-shogi-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/judkins_shogi.json) with
`python3 tools/build_archived_shogi_games.py judkins_shogi`.

BuildPlay uses the seven-piece, 6×6 amateur variant with captured-piece drops,
two-rank promotion, fourfold repetition, and a 12-point agreed impasse. The
board marks legal pieces and destinations, centers tap targets, and shows both
hands, check, the last move, and the result.
[Fairy-Stockfish setup](https://github.com/fairy-stockfish/Fairy-Stockfish/blob/master/src/variant.cpp) ·
[FESA laws](https://fesa.thelifesux.com/wp-content/uploads/2024/06/FESA-rules.pdf) ·
[Judkins variant rules](https://en.wikipedia.org/wiki/Judkins_shogi)

### Fox and Geese (Declarative) v2

Export [pinned v1](https://buildplay.fun/games/cd3db89f-1623-4669-bf1f-5d19244481f1/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`rules.txt` and `ui_instructions.txt` from the published rules and instructions,
`translations.json` without synthesized English, and `tutorial.json` with
the published tutorial text and HTML. Use sorted two-space UTF-8 JSON and
one final LF per file. Apply [fox-and-geese-declarative-v1.patch](fox-and-geese-declarative-v1.patch)
with `patch -p1 --fuzz=0`. Use the approved examples and schemas from
the [orthogonal authoring package](https://github.com/yoav-zibin/course/blob/3e51a12dbc1f42c0a87ee9ad836480790fa66e54/games/declarative/fox_and_geese_orthogonal.json).

The [Historic Arkansas Museum rules](https://www.arkansasheritage.com/docs/default-source/historic-arkansas-museum-documents/family-learning-resources/fox-and-geese18e7c9cc-62de-4e86-87ab-9d4004fffe88.pdf#page=2)
document thirteen geese, forward and sideways goose movement on the
orthogonal board, and chained captures. BuildPlay starts with geese and
lets the fox stop after any jump. The fox wins at four geese remaining
or when the geese are blocked. The geese win by trapping the fox.

The board highlights movable geese and legal landing points, marks
captures and the last move, and explains each result. The 60-move
draw is checked after positional wins. Terminal moves report an outcome
in free matches as well as matches with a pot.

### Fox and Geese (Orthogonal) v2

Export [pinned v1](https://buildplay.fun/games/02a9476e-0cbd-4f87-a70b-4e37399c7dd9/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[fox-and-geese-orthogonal-v1.patch](fox-and-geese-orthogonal-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the
[authoring package](../declarative/fox_and_geese_orthogonal.json) with
`python3 tools/build_archived_chess_family.py fox_and_geese_orthogonal`.

The [Historic Arkansas Museum rules](https://www.arkansasheritage.com/docs/default-source/historic-arkansas-museum-documents/family-learning-resources/fox-and-geese18e7c9cc-62de-4e86-87ab-9d4004fffe88.pdf#page=2)
describe orthogonal movement, a flock of thirteen, trapping, and multiple
captures. BuildPlay starts with the geese, lets the fox stop a capture chain,
and awards the fox a win at four geese remaining or if the geese cannot move.
A positional win takes precedence over the 60-move draw for either side.

The board shows the side to move, legal geese and landings, capture options,
the previous move, and the reason the match ended.

### Kamisado v2

Export [pinned v1](https://buildplay.fun/games/e0cf0888-8936-47fb-b8cd-36c4682ad60b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `unit_tests.json` and `images.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/879007763a80fba806ac8f735bb91681d7d0c998/games/declarative/kamisado.json).
Use sorted two-space UTF-8 JSON and a final LF. Apply
[kamisado-v1.patch](kamisado-v1.patch) with `patch -p1 --fuzz=0`.
The current package is [kamisado.json](../declarative/kamisado.json).

The HUCH! Single Round board layout fixes the landing colours that dictate
the next tower. Black starts at the bottom, and matching numbers identify
tower and square colours. The board highlights opening towers and legal
landings, marks the last slide, and reports a skipped turn or the reason
for a win. The documented defensive move cap remains in the single-round
BuildPlay package.
[HUCH! rulebook, page 2](https://www.zpag.net/Jeux/Kamisado_RULES_ENG.pdf#page=2)

### Bête v2

Export [pinned v1](https://buildplay.fun/games/65f3dd6f-d586-4bca-a78a-25d71140533b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `rules.txt` from
`game_logic_rules`. Export `tutorial.json` as `{html, text}` and take
`unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/bete.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[bete-v1.patch](bete-v1.patch) with `patch -p1 --fuzz=0`.
The complete authoring package is [bete.json](../declarative/bete.json).

The board shows the exposed trump card, whose turn it is, the led suit,
playable cards, and each trick winner through the final result. New matches
shuffle from the platform match seed. BuildPlay plays a single five-card
hand with 3–6 players, kings high and aces low, and permits any discard when
void in the led suit. The highest trick count wins, with a draw for tied
leaders. [Cotton-based rules reconstruction](https://jducoeur.org/game-hist/game-recon-bete.html)
· [Seymour’s 1734 rules, adapted by Cape May Living History Association](https://cmlha.com/wp-content/uploads/2023/11/card-games-handout.pdf#page=1)

### Tong-its v2

Export [pinned v1](https://buildplay.fun/games/a2923d76-ba60-465c-ad3d-f0ba6fe3258f/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `rules.txt` and
`ui_instructions.txt` from `game_logic_rules` and `game_ui_rules`.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[tong-its-v1.patch](tong-its-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/tong_its.json) uses
`python3 tools/build_archived_meld_projects.py tong_its` to regenerate its presentation.

BuildPlay plays a single three-player deal. Laying off opens the player's hand.
Four of a kind held in hand or a whole hand of melds exempts an unopened
player from being burned. If everyone is burned when the stock runs out,
all three hands count. The board distinguishes the dealer's opening play,
the ordinary draw step, a required meld after taking a discard, and a Draw
challenge. It shows every exposed meld, hand counts and terminal scoring.
The computer declares a ready Tongits hand before exposing individual melds.
[GameZone rules](https://gzone.ph/games/poker/tongits-philippines-a-simple-guide-to-gameplay-rules-and-card-melds)
· [Pagat rules](https://www.pagat.com/rummy/tong-its.html)

### Diceland v2

Export [pinned v1](https://buildplay.fun/games/97341e65-a9d6-4f8d-b891-b7b2589e2400/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `rules.txt` and
`ui_instructions.txt` from `game_logic_rules` and `game_ui_rules`. Take
`unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/diceland.json).
Normalize CRLF to LF, write sorted two-space UTF-8 JSON, and end each file
with one LF. Apply [diceland-v1.patch](diceland-v1.patch) with
`patch -p1 --fuzz=0`. The complete package is
[diceland.json](../declarative/diceland.json).

BuildPlay plays a four-dice duel for two or three players. Triples now
outrank pairs, and equal ranks compare the sum of all four dice. The board
shows the player to act, the die marked for an optional reroll, hand ranks,
round points, the most recent round result and the final score.
The [NSV Würfelland rules](https://www.nsv.de/infocenter/wuerfelland/) and
[Kidultgame Diceland rulebook](https://tesera.ru/images/items/646547/Rules.pdf)
describe separate tabletop games.

### Pass the Pigs v2

Export [pinned v1](https://buildplay.fun/games/f8ef8d77-9cb9-4f62-b19c-54dad02e55fa/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `rules.txt`,
`ui_instructions.txt`, and `description.txt` from the corresponding published
text. Join `tutorial_html` and `tutorial_text` into `tutorial.json` with keys
`html` and `text`. Use the v1 authoring package for `unit_tests.json`.
Normalize line endings to LF, write sorted two-space UTF-8 JSON, and end
each file with one LF. Apply [pass-the-pigs-v1.patch](pass-the-pigs-v1.patch)
with `patch -p1 --fuzz=0`. The complete package is
[pass_the_pigs.json](../declarative/pass_the_pigs.json).

The two-player digital variant keeps its pose frequencies, rare contact
events, and 100-point banked goal. The board shows banked and at-risk
points, legal toss and bank actions, pose names, and named scoring and
penalty results. The [Winning Moves rules](https://winning-moves.com/images/PTP_Rule_2023.pdf#page=2)
describe the base game and optional Hog Call rules.

### I Packed My Bag v2

Export [pinned v1](https://buildplay.fun/games/5044178a-7501-4cc6-bdfc-21d2848dc9bb/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `ui_instructions.txt`
from `game_ui_rules` and `tutorial.json` with the keys `html` and `text` from
`tutorial_html` and `tutorial_text`. Normalize line endings to LF, use sorted
two-space UTF-8 JSON, and end each file with one LF. Apply
[i-packed-my-bag-v1.patch](i-packed-my-bag-v1.patch) with `patch -p1 --fuzz=0`.
The complete package is [i_packed_my_bag.json](../declarative/i_packed_my_bag.json).

The board shows the first or most recently packed shape, whether to recall or
pack, recall progress, and feedback on a correct or wrong tap. BuildPlay's
two- to four-player variant starts with one of four shapes and permits repeats.
The last player in wins. When the sixth shape is packed, all remaining players
are reported as winners. [Carson Dellosa's traditional game rules](https://images.carsondellosa.com/media/cd/pdfs/Activities/FR00464.pdf#page=1)
describe the ordered recall, single addition and elimination on a mistake.

### Asara v2

Export [pinned v1](https://buildplay.fun/games/894d49d8-bc51-4b26-8de0-9251c232f1b7/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `rules.txt` and
`ui_instructions.txt` from `game_logic_rules` and `game_ui_rules`.
Normalize line endings to LF, use sorted two-space UTF-8 JSON, and end
each file with one LF. Apply [asara-v1.patch](asara-v1.patch) with
`patch -p1 --fuzz=0`. The complete package is
[asara.json](../declarative/asara.json).

BuildPlay uses a five-round worker-placement adaptation for 2–4 players.
Gather, Build and Trade each fill a spot for the round. Rest is always
available. The turn order repeats each round. The board keeps actions and
inventories together, identifies the active player and last move, explains
unavailable actions, and shows the resource bonus in the final totals.
Tied leaders share the win in the official match result.
[Ravensburger's tabletop rules, hosted by Rio Grande Games](https://www.riograndegames.com/wp-content/uploads/2013/02/Asara-Rules-RB.pdf#page=1)
describe the four-year game with buyer cards and tower sections.

### Enchanted Forest v2

Export [pinned v1](https://buildplay.fun/games/8f88d427-679c-4b31-8f6c-507a9064b644/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `unit_tests.json` from
[the v1 authoring package](https://github.com/yoav-zibin/course/blob/c61a36790be5584f2ef957332d51636f86be38e6/games/declarative/enchanted_forest.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[enchanted-forest-v1.patch](enchanted-forest-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the UI in the [authoring package](../declarative/enchanted_forest.json)
with `python3 tools/build_archived_deduction.py enchanted_forest`.

BuildPlay's two- to four-player variant uses one forward-only die, twelve
trees, exact arrival at the castle, one correct guess to win, and a 400-turn
draw. The board shows whose turn it is, the king's target, numbered trees,
private finds, castle actions, and the last move. Overshoots leave the pawn
and private discoveries in place. A wrong guess sends the pawn home without
revealing the tree. [Ravensburger’s Enchanted Forest rulebook](https://product-files.ravensburger.cloud/manuals/663422.pdf)
· [Ravensburger’s Sagaland rulebook](https://product-files.ravensburger.cloud/manuals/664387.pdf)

### Enchanted Forest v3

Export `declarative_ui.ui_code` from
[pinned v2](https://buildplay.fun/games/8f88d427-679c-4b31-8f6c-507a9064b644/versions/2)
as `ui.js` with one final LF and apply
[enchanted-forest-v2.patch](enchanted-forest-v2.patch) with `patch -p1 --fuzz=0`.
Decorative pieces explicitly disable actions. The Roll and Pass buttons
and the highlighted castle guesses remain actionable.

For Gomoku (15×15) v2, apply `gomoku-15-v1.patch` to the authoring package
pinned at [v1][gomoku-15-v1]. Extract `ui.js` from `declarative_ui.ui_code`,
`rules.txt` from `rules`, and `ui_instructions.txt` from `ui_instructions`.
Serialize the remaining UI fields as `presentation.json` and the seven
authored translations as `translations.json`. Use sorted, two-space UTF-8
JSON and a trailing newline in each file. Apply with `patch -p1`.

Gold starts on the empty 15×15 board. Five or more connected stones in a
straight line wins, and a full board without a winner draws. The board
names the active color, marks playable intersections and the last stone,
and rings every stone in the winning lines. The server rules and approved
examples are retained. [Gomocup freestyle rules][gomoku-15-freestyle] ·
[Allis et al., Go-Moku and Threat-Space Search][gomoku-15-allis]

[gomoku-15-v1]: https://buildplay.fun/games/b3646c65-3485-40e3-bd4d-925f6ed9b56a/versions/1
[gomoku-15-freestyle]: https://gomocup.org/detail-information/
[gomoku-15-allis]: https://renju.se/rif/proof/Go-Moku.pdf

### Igisoro v2

Export [pinned v1](https://buildplay.fun/games/2454219c-fdd3-40e0-8c8a-efc2f5386e56/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `rules.txt` from
`game_logic_rules`. Export `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/05c517a8e9c1320ce8aaf5a10328ca86517b5cc8/games/declarative/igisoro.json).
Use sorted two-space UTF-8 JSON, LF endings and one final LF per file. Apply
[igisoro-v1.patch](igisoro-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
[authored presentation](../declarative/igisoro.json) with
`python3 tools/build_archived_mancala_games.py igisoro`.

The [Rwanda Cultural Heritage Academy](https://artsandculture.google.com/story/igisoro-the-two-player-board-game-rwanda-cultural-heritage-academy/jgUBvDEmLDOP1w?hl=en)
and the [KinLP Igisoro game rules](https://kinlp.com/igisoro) describe territory-only
sowing and re-sowing captured seeds. BuildPlay's documented house variant starts
with four seeds in every pit, sows through both sides on one ring, scores captures
from empty inner-pit landings, and counts seeds after 360 turns if neither side
has emptied. The repair centers the legal tap areas, identifies both players and
the active turn, and shows the last start, landing, capture count and final
scores. Last-move data is recorded without altering sowing or settlement.

### Endodoi v2

Export [pinned v1](https://buildplay.fun/games/0f472d80-074d-4abe-93bd-ab934607e0e5/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `unit-tests.json`
from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/2911aeaba391fe8e9111ae111f7b97d08f6232f1/games/declarative/endodoi.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[endodoi-v1.patch](endodoi-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
[authored presentation](../declarative/endodoi.json) with
`python3 tools/build_archived_mancala_games.py endodoi`.

BuildPlay plays one game on two rows of six pits with four seeds per pit,
counterclockwise relay sowing, and a sweep for the player whose row still
holds seeds when the other row empties. Its relay safeguard finishes a
repeated relay with one last sow. Captures now use the pit physically
across the board. The board centers legal tap areas, labels the active
player and both scores, and marks the previous sow and its capture.
[Merker, *Die Masai*, pp. 36–37](https://brema.suub.uni-bremen.de/dsdk/content/titleinfo/1797386) ·
[Digital Ludeme Project's related En Gehé record](https://ludii.games/data.php?keyword=Maasai+Tanzania) ·
[Board and Pieces](https://sites.google.com/site/boardandpieces/list-of-games/endodoi)

### Dominion: Empires v2

Export [pinned v1](https://buildplay.fun/games/e5d8bc77-5f24-4802-acb7-fd7473060b5b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, `rules.txt`
from `game_logic_rules`, `ui_instructions.txt` from `game_ui_rules`, and
`translations.json` without synthesized English. Export `tutorial.json`
with `html` and `text` from the published tutorial, and `unit_tests.json`
from the v1 stored authoring package. Use sorted two-space UTF-8 JSON and one
final LF per file. Apply [dominion-empires-v1.patch](dominion-empires-v1.patch)
with `patch -p1 --fuzz=0`.

BuildPlay keeps its 2–4 seats, fixed eight card types, Engineer / City Quarter
split pile, automatic treasure and debt repayment, custom Orchard scoring,
and 30-turn cap per player. Outstanding debt blocks purchases. Played actions
stay in play through cleanup, shuffles use the platform match seed, and only
the active player sees their available coins. The compact board groups equal
cards, marks available buys and gains, and shows the latest action and final
score breakdown. [Dominion Second Edition rulebook](https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2E.pdf) ·
[Empires expansion rulebook](https://www.riograndegames.com/wp-content/uploads/2022/03/Dominion-Rules-Empires.pdf)

### Calabresella v2

Export [pinned v1](https://buildplay.fun/games/a81c0177-aaec-40c2-b132-ef96b0bde9ea/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, `rules.txt`
from `game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`.
Export `translations.json` without synthesized English and `tutorial.json`
with `html` and `text` from the published tutorial. Export `unit_tests.json`
from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/calabresella.json).
Use sorted, two-space UTF-8 JSON and one final LF per file. Apply
[calabresella-v1.patch](calabresella-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the authored UI with `python3 tools/build_archived_trick_games.py calabresella`.

BuildPlay starts directly at the four-card monte exchange with a fixed soloist
and two defenders. The board explains discards and following suit, groups and
ranks the hand, shows actual card points for each side, and preserves the latest
completed trick for review. The computer keeps stronger cards when discarding.
The deal, legal plays, scoring, and settlement retain the one-deal Solo
variant. [Pagat rules](https://www.pagat.com/tressette/calabresella.html)
· [Treccani historical rules](https://www.treccani.it/enciclopedia/giuoco_%28Enciclopedia-Italiana%29/)

### Epaminondas v2

Export [pinned v1](https://buildplay.fun/games/d63b512a-e81f-4f6d-b6ec-3bbbab2ace18/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/7a06e286ef114b412cd8318fda442fbd981bfb5d/games/declarative/epaminondas.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[epaminondas-v1.patch](epaminondas-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the authored reducer with
`python3 tools/build_archived_chess_family.py epaminondas`.

The board names the active color, highlights lead stones and destinations,
and shows numbered choices on the moving group when multiple sizes fit.
Accepted moves retain their route and capture count for history. A win
by immobilization takes precedence over the 600-move draw. BuildPlay keeps
its file-mirror rule and delayed crossing win. [Nestorgames rulebook](https://www.nestorgames.com/rulebooks/EPAMINONDAS_EN.pdf)

### Epaminondas v3

Export `declarative_ui.ui_code` from [pinned v2](https://buildplay.fun/games/d63b512a-e81f-4f6d-b6ec-3bbbab2ace18/versions/2)
as `ui.js`. Apply [epaminondas-v2.patch](epaminondas-v2.patch) with
`patch -p1 --fuzz=0`. The artwork is inert so the renderer sends taps to
the centered legal-action targets.

### Teeko v2

Export [pinned v1](https://buildplay.fun/games/bc33b70f-19a2-40db-8073-4ce1865fb3f0/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Take `unit_tests.json` from the v1 authoring
package. Use sorted two-space UTF-8 JSON and one final LF per file.
Apply [teeko-v1.patch](teeko-v1.patch) with `patch -p1 --fuzz=0`.
Rebuild the board in [teeko.json](../declarative/teeko.json) with
`python3 tools/build_archived_abstract_games.py teeko`.

The board centers taps on marked cells, names the active player, explains
placement and sliding, and shows the last action and the winning stones.
The computer checks every legal slide for an immediate win. BuildPlay uses
Scarne's standard drop, adjacent slides and 44 winning patterns, with a draw
on the third occurrence of the same board and side to move.
[John Scarne Games rules](https://gamecatalog.org/game/34108/rules#standard-rules-for-playing-teeko)

### Dayakattai v3

Export [pinned v2](https://buildplay.fun/games/5fdd8c19-41f1-4d44-82e6-7a4e813faf4e/versions/2)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Use sorted two-space UTF-8 JSON, LF line endings,
and one final LF per file. Apply [dayakattai-v2.patch](dayakattai-v2.patch)
with `patch -p1 --fuzz=0`. The complete authoring package is
[dayakattai.json](../declarative/dayakattai.json).

The board names the active seat, explains the opening and tied throws, and
separates the last throw from the last counter move. Choosing a counter now
reveals its legal destinations before committing. Tap or drag to a destination
or use a step button. BuildPlay keeps the two-player 98-square cloth board,
six counters per side, and its draw when neither side can make the cut needed
to finish. [Thamizh Koodam's cloth-board rules](https://thamizh-koodam.com/tamil-traditional-games/dhayam/rules/)
· [School Games and Activity Development Foundation](https://sgadf.com/games/moredetails/dhayakattai--66919)

### Movie Trivia v2

Export [pinned v1](https://buildplay.fun/games/86ab5011-3a8b-4240-9c46-074bf9eb4e44/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/0b8a652aa6c50a5e3b2300072a51d132e5415fac/games/declarative/movie_trivia.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[movie-trivia-v1.patch](movie-trivia-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the reducer in the [authoring package](../declarative/movie_trivia.json)
with `python3 tools/build_archived_quiz_games.py movie_trivia`.

BuildPlay's house quiz gives 2–4 players eight English-language questions each.
Correct answers earn ten points, with a draw for equal high scores. The board
shows the active player, the current question out of eight, the score and the
answer verdict. The verdict appears before pass-and-play handoff and stays
visible after computer replies. [Outset's U.S. Movies Trivia rule sheet](https://assets.unilogcorp.com/187/ITEM/DOC/OUTSET_102426897_Instruction_Installation_Manual.pdf#page=1)
documents a separate category-based game.

The revised questions use the
[AFI film catalog](https://catalog.afi.com/Film/27175-CASABLANCA),
[Academy Award records for 1973](https://www.oscars.org/oscars/ceremonies/1973/U--Z)
and [The Silence of the Lambs](https://www.oscars.org/collection-highlights/silence-lambs),
[Universal](https://www.universalpicturesathome.com/movies/back-to-the-future), and
[20th Century Studios](https://www.20thcenturystudios.com/movies/avatar).
The alias list uses names from [Lucasfilm](https://www.lucasfilm.com/productions/raiders-of-the-lost-ark/),
[Wizarding World](https://www.harrypotter.com/features/how-to-pick-the-perfect-wizard-school-for-you),
and [Disney](https://characters.disney.com/toy-story/woody).

### Demon Dice v2

Export [pinned v1](https://buildplay.fun/games/86c66702-27eb-4780-b05a-01cec67250b3/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `rules.txt` and
`ui_instructions.txt` from `game_logic_rules` and `game_ui_rules`. Use sorted
two-space UTF-8 JSON, LF endings and one final LF per file. Apply
[demon-dice-v1.patch](demon-dice-v1.patch) with `patch -p1 --fuzz=0`.
The complete authoring package is [demon_dice.json](../declarative/demon_dice.json).

BuildPlay keeps its two- or three-player duel with two ten-sided dice and one
optional reroll of the lower die per turn. Pairs beat unmatched dice. The
higher total breaks ties within each hand category. The match ends at three
round points or after nine rounds. The board groups dice by seat, shows the
valid reroll, and keeps the previous round visible. The computer keeps any
pair. The [SFR starter rulebook](https://dragondice.com/daemondice/DaemonDiceStarterRules.pdf)
describes the published tabletop game in which players build a daemon from
thirteen specialized dice.

### Demon Dice v3

Export `declarative_ui.ui_code` from [pinned v2](https://buildplay.fun/games/86c66702-27eb-4780-b05a-01cec67250b3/versions/2)
as `ui.js` with LF endings and one final LF. Apply
[demon-dice-v2.patch](demon-dice-v2.patch) with `patch -p1 --fuzz=0`.
The marked die keeps its gold face and visible numeral beneath the tap
target's transparent fill and visible outline.

### Demon Dice v4

Export [pinned v3](https://buildplay.fun/games/86c66702-27eb-4780-b05a-01cec67250b3/versions/3)
as `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use sorted two-space UTF-8
JSON, LF endings and one final LF per file. Apply
[demon-dice-v3.patch](demon-dice-v3.patch) with `patch -p1 --fuzz=0`.

Waiting players, spectators and replay viewers see the current phase without
instructions to act. The final replay frame shows the winner or draw alongside
the move counter.

### Relative Insanity v2

Export [pinned v1](https://buildplay.fun/games/aa26b638-6c5c-40a2-b2e7-dac73d6b66e8/versions/1)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from
`declarative_ui` without `ui_code`, `translations.json` without synthesized
English, `rules.txt` from `game_logic_rules`, and `ui_instructions.txt`
from `game_ui_rules`. Use sorted two-space UTF-8 JSON and one final LF per
file. Apply [relative-insanity-v1.patch](relative-insanity-v1.patch) with
`patch -p1 --fuzz=0`. The complete authoring package is
[relative_insanity.json](../declarative/relative_insanity.json).

BuildPlay's three- or four-player variant uses six rounds of secret voting.
The group with fewer votes scores when both choices receive votes and their
counts differ. [PlayMonster's game](https://playmonster.com/wp-content/uploads/2018/06/RelativeInsanityRules.pdf)
uses setup cards, punchlines, and a rotating judge. The board puts both legal
vote cards next to the question, names the active player, confirms private
votes, and explains scoring after each reveal.

### Skitgubbe v2

Export [pinned v1](https://buildplay.fun/games/9f9a696c-9a16-4c8d-8400-b0e717876bff/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui_instructions.txt` from `game_ui_rules`. Use sorted
two-space UTF-8 JSON, LF endings and one final LF per file. Apply
[skitgubbe-v1.patch](skitgubbe-v1.patch) with `patch -p1 --fuzz=0`. The authoring
package is [skitgubbe.json](../declarative/skitgubbe.json).

The board shows the gathering and shedding phases, trump, each player's card
counts, and the previous trick or pickup. Legal replies appear first in long
hands. This keeps the two-seat adaptation of [Pagat's basic rules](https://www.pagat.com/beating/skitgubbe.html),
including two-card tricks and the hidden trump indicator, with no separate
two-player draw pile.

### GIPF v2

Export [pinned v1](https://buildplay.fun/games/6a386272-b7df-4dfe-b28a-12952b3a08e5/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Export `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/gipf.json).
Use sorted two-space UTF-8 JSON, LF line endings, and one final LF per file.
Apply [gipf-v1.patch](gipf-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/gipf.json) presentation with
`python3 tools/build_archived_hex_stacks.py gipf`.

BuildPlay's house variant uses three permanent GIPF stones and 24 reserve
stones per player. Both colors recycle basic stones from lines of four or
more. An empty reserve at the start of a turn loses, and after 200 turns the
result depends on the number of stones on the board. The
[Project GIPF complete rules](https://www.gipf.com/gipf/rules/rules.html)
describe the tabletop Basic, Standard and Tournament versions, including
capture and return of pieces.

The board labels each player's reserve in their stone color. Selecting a
rim point reveals full-size tap areas at its legal neighbors. Saved turns
show the push path and reserve returns, including in replay. The final
position explains the result.

### Falling Sky v2

Export [pinned v1](https://buildplay.fun/games/33a6e4ee-1981-41e1-82b2-067f3b3184d2/versions/1)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from
`declarative_ui` without `ui_code`, `translations.json` without synthesized
English, `rules.txt` from `game_logic_rules`, and `ui_instructions.txt` from
`game_ui_rules`. Use sorted two-space UTF-8 JSON, LF endings, and one final LF
per file. Apply [falling-sky-v1.patch](falling-sky-v1.patch) with
`patch -p1 --fuzz=0`.

BuildPlay's two- to four-player variant uses nine regions, six reserve units
per seat, and eight rounds. The map shows edge adjacency and lets players
place units or select an attack source and destination directly. It shows
scores, reserves, the last action, and the final result. The rules text
describes the existing battle losses and ties. GMT's
[second-edition rulebook](https://gmtwebsiteassets.s3-us-west-2.amazonaws.com/FallingSky/FS_Rules_2018.pdf)
covers faction-specific victory conditions, card-driven eligibility, and Winter checks.

### Falling Sky v3

Export `declarative_ui.ui_code` from [pinned v2](https://buildplay.fun/games/33a6e4ee-1981-41e1-82b2-067f3b3184d2/versions/2)
as `ui.js` with LF endings and one final LF. Apply
[falling-sky-v2.patch](falling-sky-v2.patch) with `patch -p1 --fuzz=0`.
[falling_sky_ui.js](../declarative/falling_sky_ui.js) matches
`declarative_ui.ui_code` in [the authoring package](../declarative/falling_sky.json).

Region artwork declares no actions so highlighted map targets receive
placement and attack taps.

### Jass v2

Export [pinned v1](https://buildplay.fun/games/5dcd0df8-3003-43d0-9e55-1ff09a27ea2f/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`. Export
`unit_tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/57ff8d41851b811eef81bbacea0c1decc706b7d3/games/declarative/jass.json).
Use sorted two-space UTF-8 JSON, LF endings, and one final LF per file. Apply
[jass-v1.patch](jass-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
[authoring package](../declarative/jass.json) with
`python3 tools/build_archived_trick_games.py jass`.

BuildPlay keeps its four-seat, one-deal partnership format with a mandatory
choice among four trump suits and 157 points on offer. Card rank, legal
trumping, undertrumping and the lone trump Jack exception follow the
[Swisslos championship rules, sections 2.03–2.05](https://static.swisslos.ch/media/en/swisslos/jass/ssm/official-rules-swiss-schieber-championship.pdf#page=2).
The table shows partners together, makes legal cards directly tappable, and
shows the last trick's cards, winner and points before the next lead and at
the end of the deal.

### Firefly: The Game v2

Export [pinned v1](https://buildplay.fun/games/0ac0619c-f0b6-40b9-aacb-a961d5291467/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json`
without synthesized English, `rules.txt` from `game_logic_rules`, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON
and one trailing LF per file. Apply
[firefly-the-game-v1.patch](firefly-the-game-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/firefly_the_game.json) embeds its English
string table followed by [the reducer](../declarative/firefly_the_game_ui.js).

BuildPlay's 2–4-player worker-placement variant uses six rounds, one action
per seat per round, and points from building, trading, and leftover resources.
The board shows legal action spots, blocked spots and their reasons, the last
accepted action, and the final score breakdown. The
[Gale Force Nine rulebook](https://firefly.gf9games.com/GF9Images/Firefly/Rulebooks/Firefly_The_Game_Rulebook.pdf#page=7)
describes the tabletop edition's Fly, Buy, Deal and Work actions.

### Black Box v2

Export [pinned v1](https://buildplay.fun/games/6189242e-529e-43b5-b273-73323639e9a5/versions/1)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from the rest
of `declarative_ui`, `translations.json` without synthesized English,
`rules.txt` from `game_logic_rules`, and `ui_instructions.txt` from
`game_ui_rules`. Use sorted two-space UTF-8 JSON and one final LF per file.
Apply [black-box-v1.patch](black-box-v1.patch) with `patch -p1 --fuzz=0`.
Rebuild the [authoring package](../declarative/black_box.json) with
`python3 tools/build_archived_deduction.py black_box`.

The [Parker Brothers rules](https://manualzz.com/doc/54737805/parker-brothers-black-box-instructions-manual)
and [Simon Tatham's manual](https://www.chiark.greenend.org.uk/~jharvey/puzzles/puzzles.html#blackbox)
describe the ray clues. BuildPlay's two players alternate probing one shared,
randomly dealt box and each may risk a four-atom guess on their turn. The board
distinguishes usable ports, labels hits and reflections, pairs detour endpoints,
and highlights the latest result. It explains correct guesses, wrong guesses,
and the 32-shot draw before showing the hidden atoms.

### Axis & Allies: Guadalcanal v2

Export [pinned v1](https://buildplay.fun/games/b4bb523e-274e-45db-be3d-a6ebecf15728/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
`presentation.json` from the remaining declarative fields, `translations.json`
without synthesized English, `rules.txt` from `game_logic_rules`, and
`ui_instructions.txt` from `game_ui_rules`. Export `unit_tests.json` from the
stored authoring package. Use sorted two-space UTF-8 JSON and one final LF per
file. Apply [axis-allies-guadalcanal-v1.patch](axis-allies-guadalcanal-v1.patch)
with `patch -p1 --fuzz=0`.

The BuildPlay campaign uses ten zones, IPC purchases, and deterministic combat.
The first Japan turn allows attacks on neutral zones and defers Japan's
Guadalcanal victory until the USA's first turn is complete. The map shows
selectable zones, attack strength, income, the last move and the deciding
criterion at the end. The server reports wins and draws independently of
token payouts. The [Renegade tabletop rulebook](https://renegadegamestudios.com/content/File%20Storage%20for%20site/Axis%20%26%20Allies%20Guadalcanal/A%26A_Guadalcanal_Rulebook_P2_WEB.pdf#page=3)
describes the 15-point tabletop objective and dice-based combat.

### Spirit Island: Feather and Flame v2

Export [pinned v1](https://buildplay.fun/games/7a9c31eb-99d9-449a-9559-15ad22987610/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules`. Export `unit-tests.json` from the stored authoring
examples and schemas. Use LF endings, sorted two-space UTF-8 JSON and one
trailing newline per file. Apply
[spirit-island-feather-and-flame-v1.patch](spirit-island-feather-and-flame-v1.patch)
with `patch -p1 --fuzz=0`.

BuildPlay keeps its 2–4-player, nine-land co-op adaptation, its four shared
power cards and seat-specific bonuses, and its five-blight and ten-round
loss conditions. The [publisher's expansion rulebook](https://meepletron-storage.s3.us-east-2.amazonaws.com/resources/spirit_island-feather-and-flame-rulebook.pdf)
describes the official Spirit panels and optional Aspects. The
[publisher-verified base rules](https://rules.dized.com/game/zuxKPAGpQWaqnMZgld8YBg/spirit-island)
describe the cooperative objective and Invader phase.

The repair fits the board and hand into a compact viewport, aligns the
cards with their hit areas, and shows legal targets, cost, energy, whose turn
it is, and the last action. Push sources require an adjacent land with room.
Endings include a cooperative outcome and a board-level reason. Gain and
end-turn requests reject extraneous land fields.

### Chess960 v4

Export the reducer from
[pinned v3](https://buildplay.fun/games/d79ef4ac-ee55-4e88-98fe-bcfb4a59efae/versions/3)
as `ui.js`. Apply [chess960-v3-tap-artwork.patch](chess960-v3-tap-artwork.patch)
with `patch -p1 --fuzz=0`. The piece and marker art is passive, so taps reach
the centered legal origin and destination targets.

### Hearts v8

Export the reducer from
[pinned v7](https://buildplay.fun/games/c5ef8730-9876-4874-8a4d-0cf4065d5a9c/versions/7)
as `ui.js`. Apply [hearts-v7-score-clearance.patch](hearts-v7-score-clearance.patch)
with `patch -p1 --fuzz=0`. Both side-seat scores sit below the played cards.

### Yahtzee v4

Export the reducer, board definitions and viewport from
[pinned v3](https://buildplay.fun/games/fa3650a5-ef8e-4688-9306-ffa270baecd5/versions/3)
as `ui.js`, `boards.json` and `viewport.json`. Write the JSON with sorted keys,
two-space indentation and a final newline. Apply
[yahtzee-v3-tray-clearance.patch](yahtzee-v3-tray-clearance.patch) with
`patch -p1 --fuzz=0`. The move history, dice, roll action and scorecard
occupy separate rows.

### Lórum v3

Export [pinned v2](https://buildplay.fun/games/daf4d499-226a-4411-aedb-3ff4da67f41e/versions/2)
as `server.js` and `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Take `unit_tests.json` from the retained v2 authoring
package. Normalize code to LF and use sorted two-space UTF-8 JSON and a final
newline per file. Apply [lorum-v2.patch](lorum-v2.patch) with
`patch -p1 --fuzz=0`.

BuildPlay keeps its four-player, 32-card French-suited pack, eight
dealer-selected contracts, ten-led suit runs, and lowest-score-wins
scoring. [Róbert Darvas's account of Hungarian Lórum](https://mtda.hu/ADATTAR/doktar/d_dok/darvas_robert_nehany_nepszeru_kartyajatek.pdf#page=8)
and [Pagat's Hungarian rules](https://www.pagat.com/compendium/lora.html#hungarian)
document the traditional compendium and its variants.

The table shows who is up, the contract and trump, legal cards, the trick
winner, and changes to each player's score. Layout shows each played rank
once and explains when to pass. The rules report the final win or draw
independently of token payouts.

## Carrot Dash

Export [Carrot Dash v1](https://buildplay.fun/games/2803870f-bc76-426e-8327-c14b34d4331d/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without the synthesized English entry, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted JSON with two-space
indentation and one final LF per file. Apply
[carrot-dash-v1.patch](carrot-dash-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/carrot_dash.json) includes the same repair.
Regenerate the presentation with `python3 tools/build_carrot_dash.py`.

Legal destinations have centered tap targets and visible carrot costs. The
board identifies the active hare, shows the finish requirement, and reports
hare cards and their follow-up effects. An overtaking card now lands on the
first available legal square, including a salad square or the finish if the
runner qualifies.

### Spoons v2

Export [pinned v1](https://buildplay.fun/games/df474c8a-f7c8-4c6c-8f32-90c7d58b0e37/versions/1)
as `server.js` and `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `unit_tests.json` from
the retained authoring package, `rules.txt` from `game_logic_rules`, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON
and one final LF per file. Apply [spoons-v1.patch](spoons-v1.patch) with
`patch -p1 --fuzz=0`.

This three-player, one-deal adaptation keeps sequential card passes,
clockwise spoon grabs, a first-grabber win, and a 300-move draw limit. The
compact table shows the active seat, incoming card, pass and grab actions,
and the outcome. The authoritative views hide face-down passes and discards
from other seats. An exhausted stock is replenished by shuffling the discard
pile. See [Bicycle Cards](https://bicyclecards.com/how-to-play/spoons) and
[Pagat](https://www.pagat.com/passing/pig.html#spoons) for tabletop rules.

### Spoons v3

Export [pinned v2](https://buildplay.fun/games/df474c8a-f7c8-4c6c-8f32-90c7d58b0e37/versions/2)
as `server.js`, `ui.js`, `rules.txt`, `allowed_player_counts.json`, and
`translations.json` without synthesized English. Use sorted two-space
UTF-8 JSON with a final LF. Apply [the four-player repair](spoons-v2-four-players.patch)
with `patch -p1 --fuzz=0`.

The table supports three or four players. Each deal uses one fewer spoon
than players, and the final player's pass goes to the discard pile.
[Bicycle's rules](https://bicyclecards.com/how-to-play/spoons) describe the
traditional variable-size table.

### Anagrams v3

Export [pinned v2](https://buildplay.fun/games/803d10a8-be41-4d08-a70b-ea14c355fae3/versions/2)
as `server.js` and `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `unit_tests.json` from
the retained authoring package. Use sorted two-space UTF-8 JSON and one final
LF per file. Apply [anagrams-v2-rack-play.patch](anagrams-v2-rack-play.patch)
with `patch -p1 --fuzz=0`. Regenerate the embedded reducer with
`python3 tools/build_archived_word_games.py anagrams`.

The shared eight-letter rack supports typing and tapping. The board shows
the turn, claim feedback, pass streak, word counts, and final scores. At ten
claims, the player can pass. The rack pool and dictionary use PAINTING in
place of the misspelled entry. BuildPlay's turn order, scoring, and end
conditions follow its pinned rules. [Nintendo's Crosswords DS manual](https://csassets.nintendo.com/noaext/image/private/t_KA_PDF/DS_Crosswords_DS?_a=DATC1RAAZAA0#page=12)
describes the related fixed-rack word hunt.

### Anagrams v4

Export [pinned v3](https://buildplay.fun/games/803d10a8-be41-4d08-a70b-ea14c355fae3/versions/3)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Use sorted two-space UTF-8 JSON and one final
LF per file. Apply [anagrams-v3-dictionary-feedback.patch](anagrams-v3-dictionary-feedback.patch)
with `patch -p1 --fuzz=0`. The board reuses the authoritative dictionary
and gives feedback beside the rack before sending a claim.

### Dameo v2

Export [pinned v1](https://buildplay.fun/games/6f0f1855-d32b-4fc1-b232-5453ba081a3c/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Use the existing [authoring package](../declarative/dameo.json) for the stored
`unit_tests.json` and `tutorial.json`. Export the seven non-English translation
bundles to `translations.json`, and the published rules and instructions to
`rules.txt` and `ui_instructions.txt`. Use sorted two-space UTF-8 JSON and one
final LF per file. Apply [dameo-v1.patch](dameo-v1.patch) with
`patch -p1 --fuzz=0`, then restore `ui.js` as `declarative_ui.ui_code`.

The [designer's rules](https://mindsports.nl/index.php/arena/dameo/65-rules)
specify linear moves and orthogonal maximum capture with delayed removal.
BuildPlay's variant uses single-checker moves, eight-direction captures, any
complete capture route, immediate removal, promotion that ends the turn, and a
200-turn draw limit. The board highlights eligible checkers and the chosen
checker’s legal landings. Stable checker IDs and the retained route let the
board show an accepted move and replay its jumps.

### Dameo v3

Export the reducer from
[pinned v2](https://buildplay.fun/games/6f0f1855-d32b-4fc1-b232-5453ba081a3c/versions/2)
as `ui.js` and apply [dameo-v2.patch](dameo-v2.patch) with `patch -p1 --fuzz=0`.
It centers each landing hitbox on its highlighted square and names the active
player during pass-and-play.

### Kim’s Game v3

Export [pinned v2](https://buildplay.fun/games/97392eea-d35d-4d42-ad65-6d4ecd995b3d/versions/2)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from the remaining
declarative fields, `translations.json` without synthesized English, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON
with LF endings and one final LF per file. Apply [kims-game-v2.patch](kims-game-v2.patch)
with `patch -p1 --fuzz=0`. Regenerate the [authoring package](../declarative/kims_game.json)
with `python3 tools/build_archived_deduction.py kims_game`.

[The Scouts](https://www.scouts.org.uk/activities/play-kims-game/) describe
studying a tray, covering it and awarding one point per remembered item.
[Scouting America](https://www.scouting.org/cub-scout-fun-games/kims-game/)
documents a version with a penalty for incorrect answers. BuildPlay keeps
its shared eight-object tray, readiness gate, 24 choices, and one point per
correct pick for 2–10 players. The compact tray gives each available object
its own tap action and accessible name, shows whose turn it is, and reveals
the original tray and final scores after recall.

### Dominion: Alchemy v2

Export [pinned v1](https://buildplay.fun/games/58af0def-640f-45b4-ba1f-a80a8c99d597/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `unit_tests.json` from the
retained authoring package, `rules.txt` from `game_logic_rules`, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted, two-space UTF-8 JSON
and a final LF on every file. Apply [dominion-alchemy-v1.patch](dominion-alchemy-v1.patch)
with `patch -p1 --fuzz=0`.

The board groups duplicate cards and shows coin and potion prices, legal plays
and buys, and the accepted move. Terminal play reports the winner or draw and
the reason for ending. BuildPlay uses nine fixed piles, automatic treasure, an
extra card in the next Alchemist hand, and a 30-turn-per-player cap. See
[Rio Grande Games’ Alchemy rulebook](https://www.riograndegames.com/wp-content/uploads/2013/02/Dominion-Alchemy-Rules.pdf).

### Dominion: Alchemy v3

Export `server_code` from [pinned v2](https://buildplay.fun/games/58af0def-640f-45b4-ba1f-a80a8c99d597/versions/2)
as `server.js` and apply [the shuffle repair](dominion-alchemy-v2-shuffle.patch)
with `patch -p1 --fuzz=0`. Opening decks and both discard reshuffle paths
use the match random stream.

### Mini Golf Duels (Declarative) v2

Export [pinned v1](https://buildplay.fun/games/df547d72-4116-4a25-b3ae-44e3b4e44a7d/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export translations without synthesized English as `translations.json`, the state visibility
Boolean as `all_state_public.json`, and the published rules and instructions
as `rules.txt` and `ui_instructions.txt`. Use sorted two-space UTF-8 JSON
and one final LF per file. Apply
[mini-golf-duels-declarative-v1.patch](mini-golf-duels-declarative-v1.patch)
with `patch -p1 --fuzz=0`. Restore `ui.js` as `declarative_ui.ui_code` and
reuse `unit_tests` from the
[shared package at e5d753c](https://github.com/yoav-zibin/course/blob/e5d753c61e623a784b33ebc1bce4121ff5d35761/games/declarative/mini_golf_duels.json).

This record adopts the [shared course artwork and controls](../declarative/mini_golf_duels.json).
BuildPlay plays five holes with two players alternating strokes, an
eight-stroke cap per player and hole, and hazards including walls, sand,
ice, and portals. The lowest total wins and tied totals draw. Capped shots
end at the actual landing spot and the server reports the match outcome.
See the [World Minigolf Sport Federation rules](https://gov.minigolfsport.com/about-minigolf/rules-of-play)
for the underlying stroke-play scoring.

### Alice Chess v2

Export the reducer from
[pinned v1](https://buildplay.fun/games/e279c4c1-a18c-43e1-887e-1241c3fcc0db/versions/1)
as `ui.js`. Apply [alice-chess-v1-centered-targets.patch](alice-chess-v1-centered-targets.patch).
Both boards use centered legal targets, with passive piece and marker artwork.

### Alice Chess v3

Export the authoring package for
[pinned v2](https://buildplay.fun/games/e279c4c1-a18c-43e1-887e-1241c3fcc0db/versions/2).
Write the server and reducer to `server.js` and `ui.js`, the rest of
`declarative_ui` to `presentation.json`, the existing cases and schemas to
`unit_tests.json`, and the seven authored translations to `translations.json`.
Write game rules and UI instructions to `rules.txt` and `ui_instructions.txt`.
Use sorted two-space UTF-8 JSON and one final LF in each file. Apply
[the repair](alice-chess-v2-transfer-and-king-safety.patch) with
`patch -p1 --fuzz=0` and restore the changed fields.

The board marks playable pieces, distinguishes tap targets from mirror
landings, and shows the last transfer, check, promotion options and the
result. A king must make a safe step on its current board and land safely on
the other board. The two-player BuildPlay variant keeps its 160-half-move
limit and excludes castling and en passant. [FIDE Album](https://www.wfcc.ch/wp-content/uploads/album_2007-2009_sample_pages.pdf#page=11) ·
[EvoChess](https://www.evochess.com/chess-variant/alice)

### Ticket to Ride: Europe v7

Export the reducer from
[pinned v6](https://buildplay.fun/games/12cf77d0-60a9-4e88-8ce3-e59b2dcba445/versions/6)
as `ui.js`. Apply [ticket-to-ride-europe-v6-city-contrast.patch](ticket-to-ride-europe-v6-city-contrast.patch).
City names use dark text on the pale map.

### Pendulum Foundry v6

Export the reducer and piece types from
[pinned v5](https://buildplay.fun/games/882fad40-0f0d-4b95-a3bf-1efe06e50225/versions/5)
as `ui.js` and `piece_types.json`. Apply
[pendulum-foundry-v5-setup-start.patch](pendulum-foundry-v5-setup-start.patch).
Start appears inside the setup board while the rack and starter selectors remain available.

### War v7

Export the reducer, UI strings, and authored translations from
[pinned v6](https://buildplay.fun/games/12f59de6-21d0-4d89-a6ab-3c50345d5b68/versions/6)
as `ui.js`, `strings.json`, and `translations.json`. Apply
[war-v6-previous-reveal.patch](war-v6-previous-reveal.patch).
Previously revealed cards are visually distinct and stay visible across live updates, with an accessible description. Replay seeks clear the carried-over cards.

Use sorted two-space UTF-8 JSON with a final newline, excluding synthesized
English from `translations.json`. Apply the above patches with `patch -p1 --fuzz=0`.

### Chutes & Ladders (Declarative) v2

Export [pinned v1](https://buildplay.fun/games/d7f565a1-9193-4619-9733-7bedaa64406e/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export the retained authoring fixtures as `unit_tests.json`, the tutorial as
`tutorial.json`, and translations without synthesized English as `translations.json`.
Export the description, game logic rules and game UI rules as `description.txt`,
`rules.txt` and `ui_instructions.txt`. Use sorted two-space UTF-8 JSON and one
final LF per file. Apply [chutes-ladders-declarative-v1.patch](chutes-ladders-declarative-v1.patch)
with `patch -p1 --fuzz=0`. Restore the reducer to `declarative_ui.ui_code`.

The board identifies the acting player, keeps tokens at an off-board start,
distinguishes ladders from chutes, and shows the last spin and its effect above
the board. The server reports the winner in free and staked matches. BuildPlay
uses a descending opening spin order, seat order for ties, and reverse-order
token selection. Exact spins and the ladder from square 80 can reach square
100, as in the [Hasbro Retro rules](https://instructions.hasbro.com/api/download/B7742_en-us_chutes-and-ladders-game-retro-series-1978-edition.pdf).

### Blokus (Declarative) v2

Export the import package for [pinned v1](https://buildplay.fun/games/d07f20a3-91b9-4dc7-8639-7ae7a54ed056/versions/1).
Write the server and reducer to `server.js` and `ui.js`, the rest of
`declarative_ui` to `presentation.json`, and the existing test cases and
schemas, tutorial, and seven authored translations to `unit_tests.json`,
`tutorial.json`, and `translations.json`. Export the description, rules,
and UI instructions as `description.txt`, `rules.txt`, and
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and a final LF in
each file. Apply [the repair](blokus-declarative-v1.patch) with
`patch -p1 --fuzz=0` and restore the changed fields.

BuildPlay keeps its 20 × 20 board, corner starts, and advanced scoring,
with one color per player at four and a choice of either assigned opposite
color on each turn at two. [Mattel's classic rules](https://service.mattel.com/instruction_sheets/R1983%20-%20Blokus.pdf)
document corner contact, advanced scoring, and a fixed color order for the
tabletop two-player game. The tray shows playable shapes. Players can
rotate or flip a shape and choose any legal placement. The board shows
the active player, latest action, scores, and result. Passing requires every
color controlled by the active player to be blocked.

### Blokus (Declarative) v3

Export `ui.js`, `presentation.json`, `translations.json`, `tutorial.json`,
and `ui_instructions.txt` from
[pinned v2](https://buildplay.fun/games/d07f20a3-91b9-4dc7-8639-7ae7a54ed056/versions/2)
using the same format. Apply [the repair](blokus-declarative-v2.patch)
with `patch -p1 --fuzz=0`. Selecting a shape focuses the board on its legal
placements. Players can change the shape, or use the placement button
when only one square fits the chosen orientation.

### Hasami Shogi v2

Export [pinned v1](https://buildplay.fun/games/943fbf1f-38cd-4f3d-8a1a-97554bedd1bb/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Take the original authoring fixtures from
[`games/declarative/hasami_shogi.json`](../declarative/hasami_shogi.json)
as `unit_tests.json`. Export the seven authored translations as
`translations.json` and the UI instructions as `ui_instructions.txt`.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](hasami-shogi-declarative-v1.patch) with `patch -p1 --fuzz=0`
and restore `ui.js` to `declarative_ui.ui_code`.

The board identifies the side to move, marks movable pieces and destinations,
and shows remaining pieces, the last move, captures, and the reason the match
ended. BuildPlay uses nine pieces per side, orthogonal slides, line and corner
captures, victory at one or fewer opposing pieces or when the opponent is
blocked, and a 400-move draw. The [Japan Shogi Association](https://www.shogi.or.jp/knowledge/hasami_shogi/)
documents the shared setup and movement rules and its own edge-capture and
victory rules. The [capture-to-one variant](https://rules.moddable.games/shogi/variants/hasami-shogi/)
documents the corresponding corner-capture and material victory rules.

### History Trivia v2

Export [pinned v1](https://buildplay.fun/games/141261c6-4821-451a-93f3-6b1b8177587f/versions/1)
as `server.js`, `ui.js`, `presentation.json` with the remaining portable
UI fields, `translations.json` without synthesized English, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON
and a trailing LF. Apply [history-trivia-v1.patch](history-trivia-v1.patch)
with `patch -p1 --fuzz=0`. Regenerate the authoring package's UI with
`python3 tools/build_archived_quiz_games.py history_trivia`.

The compact board identifies the active player, prompts for a blank answer,
keeps the human's feedback visible after computer turns, and shows the top
score at the end. The question bank specifies the Western Roman Empire,
identifies Magellan as the expedition's original leader, and names the
Stockton and Darlington Railway. Scoring respects negative year signs and
accepts common Independence Day date wording and the punctuated
abbreviation in “U.S. Civil War”.

BuildPlay uses individual turns for 2–4 players, with eight English questions
per person, ten points for a correct answer, and a draw for tied leaders.
[University Games' Pub Trivia](https://www.universitygames.com/games/party/09183)
· [Metropolitan Museum of Art](https://resources.metmuseum.org/resources/metpublications/pdf/Ennion_Master_of_Roman_Glass.pdf#page=32)
· [Library of Congress](https://blogs.loc.gov/maps/2019/09/sailing-the-early-seas-with-portolan-charts/)
· [National Railway Museum](https://blog.railwaymuseum.org.uk/2025-celebrating-200-years-of-the-stockton-darlington-railway/)
· [National Archives](https://visit.archives.gov/whats-on/explore-exhibits/celebration)

### Tikal v2

Export [pinned v1](https://buildplay.fun/games/b43e2ad2-b58e-4435-b497-41cafdfd4d4f/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`. Export
the approved examples and schemas from the v1
[authoring package](https://github.com/yoav-zibin/course/blob/2e997c7d61914e64967115123b3fbcf49ff493a6/games/declarative/tikal.json) as `unit_tests.json`.
Use sorted two-space UTF-8 JSON and a final LF. Apply
[the repair](tikal-v1.patch) with `patch -p1 --fuzz=0` and restore `ui.js`
to `declarative_ui.ui_code`. Regenerate the current authoring renderer with
`python3 tools/build_archived_panel_games.py tikal`.

BuildPlay uses a nine-region area-control variant for 2–4 players with six
reserve units each and eight turns per player. The board now reflects the
actual orthogonal adjacency and guides placement and attacks. It shows the
active player, reserves, scores, last action, and both combat totals. A
repelled attack costs exactly one attacking unit. On a capture, the
committed attackers occupy the target and the defending stack is removed.
The [Rio Grande Games rulebook](https://www.riograndegames.com/wp-content/uploads/2013/02/Tikal-Rules.pdf)
describes the tabletop game's terrain hexagons, action points, and scoring
rounds.

### Russian Railroads v2

Export [pinned v1](https://buildplay.fun/games/0bb7a246-aa7e-46ee-bf73-c71e111e87b7/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, `rules.txt` from `game_logic_rules`, and
`ui_instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON
and a final LF. Apply [the repair](russian-railroads-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.

The board keeps the resource table and action spaces together, shows the
active player and last action, explains occupied or unaffordable actions, and
shows the final resource bonus. BuildPlay uses six rounds with one action per
player per round, fixed seat order, and shared first place for tied leaders.
The [publisher's rulebook](https://cdn.svc.asmodee.net/production-zman/uploads/2024/10/ultimate_railroads_rulebook-v2_en.pdf#page=7)
documents the tabletop worker-placement system that inspired the simplified
resource variant.

### A House Divided v2

Export [pinned v1](https://buildplay.fun/games/9a054693-75db-4fab-93be-c1c23215ba5c/versions/1)
as `server.js`, `ui.js`, `presentation.json` with the remaining portable
UI fields, `translations.json` without synthesized English, `rules.txt`
from `game_logic_rules`, and `ui_instructions.txt` from `game_ui_rules`.
Use sorted two-space UTF-8 JSON and a trailing LF. Apply
[a-house-divided-v1.patch](a-house-divided-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the authoring renderer with
`python3 tools/build_archived_panel_games.py a_house_divided`.

The seven-region BuildPlay variant shows connections, ownership, reserves,
points, round and active player together. Attack selection uses the
authoritative source and destination pairs. The map shows the last action
and the two combat totals. A repelled attack costs the attacker exactly
one unit. The defender keeps the region at full strength. The existing
capture, defender-wins-ties, and nine-actions-per-player rules govern play.

[GMT Games' Designer Edition](https://www.gmtgames.com/p-1124-a-house-divided-designer-edition.aspx)
and its [draft rules](https://gmtwebsiteassets.s3.us-west-2.amazonaws.com/AHouseDivided/AHD3_Rules.pdf)
describe the published campaign used as a reference. BuildPlay uses its own
compact map, combat and scoring.

### Spyfall v2

Export [pinned v1](https://buildplay.fun/games/8bdbfc0a-5e65-4431-893a-66d01ded7df4/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Use sorted two-space UTF-8 JSON and one final LF
per file. Apply [the repair](spyfall-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/spyfall.json) with
`python3 tools/build_archived_roles.py spyfall`.

BuildPlay uses two one-word hint rounds for three or four players, a
unique plurality to catch the spy, and an optional guess on the spy's
voting turn. The [Hobby World/Cryptozoic rulebook](https://cdn.1j1ju.com/medias/99/c4/5e-spyfall-rulebook.pdf)
describes the tabletop version's timed questions and unanimous accusations.

The board retains both rounds of hints and shows the turn, vote tally,
and reason the round ended, then reveals the spy and location. Players
confirm their vote or guess before sending it. Hints must be a single
word and guesses can use the localized list of locations.

### Czech Draughts v2

Export [pinned v1](https://buildplay.fun/games/99656b6e-f623-4da9-88e6-26f2b3d1bf9f/versions/1)
as `ui.js` with a final LF. Apply [the repair](czech-draughts-v1-centered-targets.patch) with
`patch -p1 --fuzz=0`.

Legal tap targets are centered on the pieces and destination squares. Decorative artwork passes taps through to the legal target.

### Czech Draughts v3

Export [pinned v2](https://buildplay.fun/games/99656b6e-f623-4da9-88e6-26f2b3d1bf9f/versions/2)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export `game_logic_rules` as `rules.txt`, `game_ui_rules` as
`ui_instructions.txt`, and the seven submitted locales as `translations.json`.
Take `unit_tests.json` from the v2 authoring package at `5c8ac557`.
Use sorted two-space UTF-8 JSON, LF endings, and a final newline. Apply
[the repair](czech-draughts-v2.patch) using `patch -p1 --fuzz=0` and
restore `ui.js` to `declarative_ui.ui_code`. The
[authoring package](../declarative/czech_draughts.json) contains the complete
candidate. Rebuild its presentation with
`python3 tools/build_archived_chess_family.py czech_draughts`.

Men capture forward. King captures take priority, and players may choose any
eligible capture route and must finish it. BuildPlay keeps its 200-turn draw.
The board marks the side to move and eligible pieces, previews jump chains, and
shows the last move, promotion, and the reason for a win or draw.
[Czech Draughts Federation rules via IDF](https://idf64.org/2013/czech-draughts-one-of-draughts-64/)
· [Full Czech rules, articles 3–7](https://new.deskovehry.cz/index.php?title=%C4%8Cesk%C3%A1_d%C3%A1ma).

### Italian Draughts v2

Export [pinned v1](https://buildplay.fun/games/e6f41d60-2813-44d4-aa7b-3d8526b5a1cb/versions/1)
as `ui.js` with a final LF. Apply [the repair](italian-draughts-v1-centered-targets.patch) with
`patch -p1 --fuzz=0`.

Legal tap targets are centered on the pieces and destination squares. Decorative artwork passes taps through to the legal target.

### Canadian Checkers v3

Export [pinned v2](https://buildplay.fun/games/ce7e61d2-cc3f-4d5f-95ca-727fdf02852a/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_ui_rules`
as `ui_instructions.txt`. Take `unit_tests.json` from the v2 authoring
package at commit `1aaa752`. Use sorted two-space UTF-8 JSON, LF endings
and a final LF. Apply [the repair](canadian-checkers-v2.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` as `declarative_ui.ui_code`.
Rebuild the checked-in presentation with
`python3 tools/build_archived_chess_family.py canadian_checkers`.

The board identifies the active side and selectable pieces. Dots show quiet
landings, and × shows jump landings. A jump-chain preview moves the checker
and marks pieces already jumped until the whole move is submitted. The
public last move supports replay, capture totals and promotion feedback.
Results distinguish a piece-out win, a blocked opponent and the move-limit draw.

BuildPlay uses the 12×12, 30-piece Canadian variant with the light side
opening, backward captures, flying kings, maximum captures with equal
piece values, removal after the chain, and crowning only on the final
landing. Its 200-move draw is retained.
[FMJD variant survey](https://www.fmjd.org/downloads/variants/Checkers_families_and_rules_28-9-2018.pdf#page=11)
· [FMJD international draughts rules](https://www.fmjd.org/docs/Annex_1.pdf).

### Canadian Checkers v2

Export [pinned v1](https://buildplay.fun/games/ce7e61d2-cc3f-4d5f-95ca-727fdf02852a/versions/1)
as `ui.js` with a final LF. Apply [the repair](canadian-checkers-v1-centered-targets.patch) with
`patch -p1 --fuzz=0`.

Legal tap targets are centered on the pieces and destination squares. Decorative artwork passes taps through to the legal target.

### Konane v9

Export [pinned v8](https://buildplay.fun/games/0c1abcbd-4c84-4925-a796-322ef22ea593/versions/8)
as `ui.js` with a final LF. Apply [the repair](konane-v8-grid-origin.patch) with
`patch -p1 --fuzz=0`.

The grid uses the viewport origin before scaling, so its intersections align with the stones.

### Dobutsu Shogi v7

Export [pinned v6](https://buildplay.fun/games/2c52e88d-f9e7-4210-bb35-233c9d08ef64/versions/6)
as `ui.js` with a final LF. Apply [the repair](dobutsu-shogi-v6-opening-slide.patch) with
`patch -p1 --fuzz=0`.

The board animates one-square piece transfers, including captures, when successive live states show the same owner moving a piece. Replay remains static.

### Dobutsu Shogi v8

Export [pinned v7](https://buildplay.fun/games/2c52e88d-f9e7-4210-bb35-233c9d08ef64/versions/7)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui-instructions.txt` with a final LF. Use sorted two-space UTF-8 JSON and
preserve JavaScript line endings. Apply
[the repair](dobutsu-shogi-v7-player-repair.patch) with `patch -p1 --fuzz=0`
and restore `ui.js` to `declarative_ui.ui_code`.

The compact board shows both reserves, whose turn it is, selectable animals,
legal moves and captures, the last move, and the reason the game ended.
Captured Hens turn back into Chicks. Terminal moves report wins or draws
through the match API, including in zero-token games.

BuildPlay uses the 3×4, two-player game with automatic promotion. Its published
variant restricts Chick drops by file and far rank, awards immediate far-rank
Try wins, and draws after 120 plies. Nekomado allows unrestricted drops as a
Chick, requires a safe Try, and uses threefold repetition.
[Nekomado rules](https://nekomado.com/wp/wp-content/uploads/2023/04/jp.pdf) ·
[Japan Ladies Professional Shogi Association](https://joshi-shogi.com/5965/).

### Catan v17

Export [pinned v16](https://buildplay.fun/games/eef4cdd2-ab5a-4e00-a3c9-9e801e7239c9/versions/16)
as `ui.js`, `strings.json`, `viewport.json` and `translations.json`.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](catan-v16-build-guide.patch) with `patch -p1 --fuzz=0`.

The board shows build costs after setup. Legal road, settlement and city
targets have distinct colors and accessible labels. The packaged board
geometry uses compact JSON with the same coordinates.

### ERS (Declarative) v2

Export [pinned v1](https://buildplay.fun/games/64f3d00a-6917-4da6-8bc9-4d711bd048d6/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Use the retained v1 authoring cases and schemas for `unit_tests.json`.
Export the seven authored translations to `translations.json`, the
tutorial text and HTML to `tutorial.json`, and the description, rules,
and instructions to `description.txt`, `rules.txt`, and
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and a final LF.
Apply [the repair](ers-declarative-v1.patch) with `patch -p1 --fuzz=0`.

The board shows the active seat, card counts, the bottom and newest
cards, and the current challenge or slap pattern. It also shows the
accepted action, pile collection and winner. An exhausted responder
cannot hand a challenge back to its challenger. Consecutive ranks wrap
from ace to two in either direction. The rules resolve the 600-flip
limit and report the winner independently of token payouts. Match state
stores compact card IDs while the filtered view provides card faces and
structured feedback.

[Bicycle's Egyptian Rat Screw rules](https://bicyclecards.com/how-to-play/egyptian-rat-screw)
describe the tabletop challenges and slap patterns. BuildPlay uses 2–7
players, 54 cards, one-card false-slap penalties, and seat priority for
slaps. A player with no cards can still claim a pile on their slap turn.

### Snakes and Ladders (catalog ID `1da58a86-f2b6-41a4-b582-d8e9ee37c7f3`) v2

Export the reducer from
[pinned v1](https://buildplay.fun/games/1da58a86-f2b6-41a4-b582-d8e9ee37c7f3/versions/1)
as `ui.js` and the rest of `declarative_ui` as `presentation.json`. Use sorted,
two-space UTF-8 JSON and a final LF. Apply
[the repair](snakes-and-ladders-catalog-v1.patch) with `patch -p1 --fuzz=0`
and restore `ui.js` to `declarative_ui.ui_code`.

The spinner and token choices sit above the board. The header shows opening
spins, the first racer, and the last spin and its effect even when a player
wins. Highlighted squares identify the start of a jump and the final landing.
BuildPlay uses 2–4 players, descending opening spins with ties in seat order,
and reverse-order token selection. An exact spin or the ladder from square 80
can reach 100, as in the [Hasbro Retro rules](https://assets-us-01.kc-usercontent.com/500e0a65-283d-00ef-33b2-7f1f20488fe2/9993cf54-5c86-40a4-b386-c0194b98bb9a/B77420920_Retro_Chutes_and_Ladders_INST_15_FAR.pdf#page=1).

### Halma v2

Export [pinned v1](https://buildplay.fun/games/460ecb02-4f82-4cbb-832f-ff6b294ea729/versions/1)
as `ui.js` and `server.js`, preserving both strings' line endings,
`presentation.json` without `ui_code`, and `translations.json` without
synthesized English. Export `rules.txt` and `ui_instructions.txt` from
`game_logic_rules` and `game_ui_rules`, and take `unit_tests.json` from
the v1 authoring package. Use sorted two-space UTF-8 JSON with a final LF.
Apply [halma-v1.patch](halma-v1.patch) with `patch -p1 --fuzz=0`. The complete
v2 authoring package is [halma.json](../declarative/halma.json).

Halma marks movable pieces, distinguishes steps from jumps, and previews
the current jump chain with undo and end-turn controls. Camp counters, the
active player's name, and the last accepted move remain visible during play.
The server validates each submitted route independently, so two paths can
reach the same square. Accepted jumps replay in order.

BuildPlay retains the two-player 10×10 game, ten pieces per side, and its
240-ply draw. The [Green Box of Games rulebook](https://greenboxofgames.com/wp-content/uploads/2017/08/greenbox-2-0-rules-english-aug2017.pdf#page=28)
documents the setup and movement; [BrainKing's 10×10 rules](https://brainking.com/en/GameRules?tp=34)
also describe optional jump chaining and confirm that jumped pieces stay
on the board.

### Cucù v2

Export [pinned v1](https://buildplay.fun/games/637d9845-bc7f-4180-beda-507ec3a68bff/versions/1)
as `ui.js`, `server.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui_instructions.txt`
from `game_ui_rules`. Use the v1 authoring package's `unit_tests` for
`unit_tests.json`. Use sorted two-space UTF-8 JSON and LF line endings with
one final LF. Apply [cucu-v1.patch](cucu-v1.patch) with `patch -p1 --fuzz=0`.
The complete authoring package is [cucu.json](../declarative/cucu.json).

The table shows the acting player, dealer, lives, last action and public
round reveal. The server keeps the dealer's last action through the redeal.
BuildPlay uses the [standard-pack Cuckoo rules](https://www.pagat.com/cuckoo/cuckoo.html)
with three seats, three lives, a redeal when all remaining players tie on
their last life, and a 30-round limit.

### Cucù v3

Export [pinned v2](https://buildplay.fun/games/637d9845-bc7f-4180-beda-507ec3a68bff/versions/2)
`declarative_ui.ui_code` as `ui.js` with a final LF and apply
[cucu-v2.patch](cucu-v2.patch) with `patch -p1 --fuzz=0`. The private card is
display-only. The Keep and Swap buttons remain the turn actions.

### Hexagonal Chess v2

Export [pinned v1](https://buildplay.fun/games/e53bb1ba-df74-4508-b9fe-70a052443afc/versions/1)
as `ui.js` with a final LF. Apply [the repair](hexagonal-chess-v1-centered-targets.patch) with
`patch -p1 --fuzz=0`.

The legal origin and destination targets are centered on the board cells.
Decorative artwork passes taps through to the legal targets. Hexagonal targets fit within the staggered rows.

### Hexagonal Chess v3

The [complete authoring package](../declarative/hexagonal_chess.json) contains
the repair to [pinned v2](https://buildplay.fun/games/e53bb1ba-df74-4508-b9fe-70a052443afc/versions/2).
It places White at the bottom, marks legal origins, distinguishes quiet moves
from captures, and shows check, promotion choices and the previous move.
Pawns promote on the final cell of every file and legal moves exclude king
captures. The custom nine-pawn setup uses McCooey-style diagonal pawn captures,
stalemate draws, and a 200-half-move limit. See the published comparisons for
[McCooey's chess](https://www.greenchess.net/en/rules.php?v=mccooey) and
[Gliński's chess](https://www.greenchess.net/en/rules.php?v=glinski).

### King of the Hill v2

Export [pinned v1](https://buildplay.fun/games/449079b8-48c7-4e1a-b843-d94427561957/versions/1)
as `ui.js` with a final LF. Apply [the repair](king-of-the-hill-v1-centered-targets.patch) with
`patch -p1 --fuzz=0`.

The legal origin and destination targets are centered on the board cells.
Decorative artwork passes taps through to the legal targets.

### King of the Hill v3

Export [pinned v2](https://buildplay.fun/games/449079b8-48c7-4e1a-b843-d94427561957/versions/2)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_logic_rules`
and `game_ui_rules` as `rules.txt` and `ui_instructions.txt`. Take
`unit_tests.json` from the v2 authoring package. Use sorted two-space UTF-8
JSON, LF line endings, and one final LF per file. Apply
[the repair](king-of-the-hill-v2.patch) with `patch -p1 --fuzz=0`.
The complete package is [king_of_the_hill.json](../declarative/king_of_the_hill.json).

The board marks the hill and legal actions, identifies the side to move and
check, names promotion choices, and shows the last move and result. Two lone
kings can still win by reaching the center. The
[Lichess variant rules](https://lichess.org/variant/kingOfTheHill) and
[implementation](https://github.com/lichess-org/scalachess/blob/master/core/src/main/scala/variant/KingOfTheHill.scala)
document the hill win and continued play with only kings. BuildPlay's
300-half-move draw limit remains in effect.

### Cucumber v2

Export [pinned v1](https://buildplay.fun/games/80e7c0db-e015-4ad4-9bf3-de5c1aacc1fb/versions/1)
as `ui.js`, `server.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, `ui_instructions.txt` from `game_ui_rules`, and
`tutorial.html` from `tutorial_html`. Take `unit_tests.json` from the v1
authoring package. Use sorted two-space UTF-8 JSON and LF line endings with
one final LF. Apply [cucumber-v1.patch](cucumber-v1.patch) with
`patch -p1 --fuzz=0`. The complete package is [cucumber.json](../declarative/cucumber.json).

The board shows the active player, playable cards, deal and trick numbers,
the previous trick, and penalty totals. The server keeps the final trick
visible through redeal, uses the platform's seeded gameplay randomness, and
awards a trick led with an ace to the leader even if another ace is forced.
[Pagat's Agurk and Gurka rules](https://www.pagat.com/last/cucumber.html)
document the trick-taking and ace rules. BuildPlay uses a two-player match
of five deals, each with seven tricks, and sums last-trick penalties.

### War (Declarative) v2

Export the [pinned v1](https://buildplay.fun/games/1916785e-bb93-4745-bddc-e05fb99aa465/versions/1)
server and reducer as `server.js` and `ui.js`, the remaining declarative fields
as `presentation.json`, and the translations excluding synthesized English as
`translations.json`. Use sorted two-space UTF-8 JSON and one final LF per file.
Apply [war-declarative-v1.patch](war-declarative-v1.patch) with
`patch -p1 --fuzz=0`. It also writes `unit_tests.json` with the refreshed
publication examples and existing schemas.

The two-player game deals 26 cards each, ranks Aces high, and queues captured
cards at the bottom after shuffling them. A war uses one card face down and
one face up. A player with one card reveals it directly. The first to run out
at a tied reveal loses, or both draw if they run out together.
[Bicycle](https://bicyclecards.com/how-to-play/war/) describes the base game.
[Pagat](https://www.pagat.com/war/war.html) describes short-deck alternatives.

The table names the active player, highlights the legal deck, and shows both
decks, the pile, flip progress, and the winner or draw. The opening seat flips
first in each comparison. A player who wins a tied reveal by exhaustion now
collects the pile, and each terminal move reports the match outcome.

### Mini Golf Duels (Declarative) v3

Export [pinned v2](https://buildplay.fun/games/df547d72-4116-4a25-b3ae-44e3b4e44a7d/versions/2)
as `ui.js` and sorted two-space UTF-8 `piece_types.json`, both with a final
LF. Apply [the aim guide repair](mini-golf-duels-declarative-v2-aim-guide.patch)
with `patch -p1 --fuzz=0`.

The live putt shows a dotted aim arrow above the course artwork. The guide
uses the current angle and power and leaves the existing shot rules in place.

### Chapaev v2

Export the [pinned v1](https://buildplay.fun/games/6c897ef0-d2b5-4024-9db7-5a3729581192/versions/1)
reducer to `ui.js`, the other declarative fields to `presentation.json`,
and the translations excluding synthesized English to `translations.json`.
Export `game_ui_rules` as `ui_instructions.txt` and `all_state_public`
as `all_state_public.json`. Use sorted two-space UTF-8 JSON and one final LF per file.
Apply [chapaev-v1.patch](chapaev-v1.patch) with `patch -p1 --fuzz=0`.

The [publisher's rule booklet](https://www.10kor.ru/Pravila/04920-50-%D0%B8%D0%B3%D1%80-%D0%9F%D0%A0%D0%90%D0%92%D0%98%D0%9B%D0%90.pdf#page=4)
describes eight checkers per side, knockoffs and extra flicks. The
[Chuvash National Museum tournament rules](https://chnmuseum.ru/news/в-чебоксарах-пройдет-турнир-по-игре-шашки-чапаева/)
describe moving the round winner's row forward. BuildPlay uses eight directions
and a four-square range, with one knock per shot. A knock from at least two
squares away gives another shot. Rows meeting wins the match. Thirty quiet
shots draw a round, and three drawn rounds draw the match.

The board identifies the active color, the last shot and round results. Aim
markers distinguish a slide, knock, extra shot and lost checker. Direction
buttons cover shots with no target square, including immediate board exits
and shots blocked by an adjacent friendly checker. Selection clears after an
accepted move. Both players see the full board, so the package enables public
state for pass-and-play.

### Mastermind Duel v2

Export the [pinned v1](https://buildplay.fun/games/7e8a3ad8-ed95-40ca-987f-e14d21bc720b/versions/1)
reducer as `ui.js`, the rest of the declarative package as `presentation.json`,
and translations excluding synthesized English as `translations.json`. Use
sorted two-space UTF-8 JSON and one final LF in each file. Apply
[mastermind-duel-v1.patch](mastermind-duel-v1.patch) with `patch -p1 --fuzz=0`.
The complete package is [mastermind_duel.json](../declarative/mastermind_duel.json).

The compact board brings the numbered palette and draft above the guess
history. It identifies the phase and active player, puts both matching-color
counts beside each guess, and reveals both codes at the end. The guess
history opens with the newest rows and keeps earlier pages available.
The [Pressman rules](https://www.gameon.cafe/Pdf/GameInstructions/Mastermind_EN.pdf#page=2)
describe the four-peg codes, repeated colors, and feedback. In BuildPlay both
players set a code and take turns guessing. The first to crack a code wins.
Two sets of ten unsuccessful guesses result in a draw.

### Mastermind (Shared Code) v2

Export [pinned v1](https://buildplay.fun/games/4641508d-a213-4f2f-9fe6-4232147d1273/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui-instructions.txt` from `game_ui_rules`.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[mastermind-shared-code-v1.patch](mastermind-shared-code-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the [authoring package](../declarative/mastermind_shared_code.json)
with `python3 tools/build_archived_guess_games.py mastermind_shared_code`.

One to four players guess the same generated code of four pegs from six
colors, with repeats allowed. The first exact guess wins. If every player
uses ten guesses, the match is a draw. The board names the active player,
puts Undo and Guess beside the draft, shows both clue counts in shared
history, and reveals the code with the result.
[Hasbro rules](https://www.hasbro.com/common/documents/430e4f3f6bfd10148a8ef35124427085/E0A7EB4950569047F5C0080A51F685F8.pdf#page=2)
· [Pressman rules](https://www.gameon.cafe/Pdf/GameInstructions/Mastermind_EN.pdf#page=2)

For v3, export `ui.js` from [pinned v2](https://buildplay.fun/games/4641508d-a213-4f2f-9fe6-4232147d1273/versions/2)
and apply [mastermind-shared-code-v2.patch](mastermind-shared-code-v2.patch)
with `patch -p1 --fuzz=0`. Transparent target fills keep peg colors and
button text legible. In-game paging is available during an active turn.
The Portal match history remains available to review previous turns.

### Hare and Hounds v2

Export [pinned v1](https://buildplay.fun/games/9880c088-3031-4a20-b1e2-edb1772f7ff6/versions/1)
as `ui.js` (the reducer), `presentation.json` (the other declarative
fields), `translations.json` (exclude synthesized English), and
`ui_instructions.txt` (the English game UI rules). Use sorted two-space UTF-8
JSON and one final LF per file. Apply [the repair](hare-and-hounds-v1.patch)
with `patch -p1 --fuzz=0`.

[UC Berkeley GamesCrafters](https://gamescrafters.berkeley.edu/games.php?game=hareandhounds)
and [ThinkFun](https://legacy.thinkfun.com/wp-content/uploads/2015/10/HareAndHounds.pdf)
describe the eleven-point pursuit game and the movement restrictions.
BuildPlay starts with the hounds and awards the hare a win for reaching the
left tip, blocking every hound move, or accumulating ten sideways hound
moves. Hounds win by trapping the hare. The 200-ply draw guard remains in
the rules.

The board identifies the active role and the reason for a win, distinguishes
movable hounds from destinations, and offers the hare's legal destinations
at the start of its turn. A selected piece can move by tap or drag. A gold
path shows the latest step when the board receives consecutive positions.

### 1001 v2

Export the [pinned v1](https://buildplay.fun/games/b972db13-6c02-4cf3-831d-30edfcad4332/versions/1)
rules engine and reducer to `server.js` and `ui.js`, the other declarative
fields to `presentation.json`, and the translations excluding synthesized
English to `translations.json`. Export `game_ui_rules` as `ui_instructions.txt`.
Use sorted two-space UTF-8 JSON and a final LF per file. Apply
[one-thousand-one-v1.patch](one-thousand-one-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/one_thousand_one.json) embeds the authored
code with `python3 tools/build_archived_trick_games.py one_thousand_one`.

[Labbé's Tausendeins rules](https://www.labbe.de/kinderideen/tausendeins) describe
the two-player, 24-card setup and suit-based marriage bonuses. BuildPlay uses
up to three deals, its stock-dependent following rules and the 1001-point
target. The table names the player to act, explains legal replies, and shows
pair bonuses, trump, and scores. The previous trick and its winner stay visible
as the next trick starts, including across a redeal.

### Dominion: Cornucopia v3

Export `server_code` from [pinned v2](https://buildplay.fun/games/65925258-7f49-404b-96ec-e6a4c94dbd1d/versions/2)
as `server.js` and apply [the shuffle repair](dominion-cornucopia-v2-shuffle.patch)
with `patch -p1 --fuzz=0`. Opening decks and discard reshuffles use the
match random stream.

### Dominion: Intrigue v6

Export `server_code` from [pinned v5](https://buildplay.fun/games/da81c5be-d96a-45f4-9d0c-565ea248db9b/versions/5)
as `server.js` and apply [the shuffle repair](dominion-intrigue-v5-shuffle.patch)
with `patch -p1 --fuzz=0`. Opening decks and discard reshuffles use the
match random stream.

### Dominion: Renaissance v2

Export [pinned v1](https://buildplay.fun/games/15caad5c-330c-400e-aed0-0091b887f74f/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, the retained authoring
`unit_tests.json`, and `game_ui_rules` as `ui_instructions.txt`. Use sorted
two-space UTF-8 JSON and a final LF per file. Apply
[dominion-renaissance-v1.patch](dominion-renaissance-v1.patch) with
`patch -p1 --fuzz=0`, then restore `ui.js` as `declarative_ui.ui_code`.

The board groups identical cards, marks legal actions, and shows costs,
remaining stock, available coins and buys, and the last public action.
Villains stay in play until cleanup, where they join the discard. The game
reports the winner or draw separately from token settlement. BuildPlay uses
a fixed eight-pile supply, automatic treasure, simplified Villain,
Experiment, Projects and Flag effects, and a 30-turn-per-player cap.
[Rio Grande Games' Renaissance rules](https://www.riograndegames.com/wp-content/uploads/2022/03/Dominion-Rules-Renaissance.pdf) ·
[Base Dominion rules](https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2nd.pdf)

### Dominion: Renaissance v3

Export `server_code` from [pinned v2](https://buildplay.fun/games/15caad5c-330c-400e-aed0-0091b887f74f/versions/2)
as `server.js` and apply [the shuffle repair](dominion-renaissance-v2-shuffle.patch)
with `patch -p1 --fuzz=0`. Opening decks and discard reshuffles use the
match random stream.

### Would You Rather v2

Export [pinned v1](https://buildplay.fun/games/9d194cfb-928d-4d05-9327-a8db5fc1bc82/versions/1)
as `ui.js` with a final LF. Apply [the repair](would-you-rather-v1-caption-fit.patch) with
`patch -p1 --fuzz=0`.

Round captions and card text stay within their panels, and roster captions stay within each player column.

### Authors v2

Export [pinned v1](https://buildplay.fun/games/8a1e2afa-5445-4aea-a99d-ece1e5d35cde/versions/1)
as `ui.js` with a final LF. Apply [the repair](authors-v1-roster-fit.patch) with
`patch -p1 --fuzz=0`.

Player names and card and set counts stay in their own scoreboard columns.

### Authors v3

Export [pinned v2](https://buildplay.fun/games/8a1e2afa-5445-4aea-a99d-ece1e5d35cde/versions/2)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
`presentation.json` from the remaining presentation fields, `translations.json`
without synthesized English, and `ui-instructions.txt` from `game_ui_rules`.
Take `unit-tests.json` from the `unit_tests` field in the
[v2 authoring baseline](https://github.com/yoav-zibin/course/blob/696fb33968ebf474c6d46d3f37608c9ac20ceb0b/games/declarative/authors.json).
Use sorted two-space UTF-8 JSON with LF line endings and a final LF in each file.
Apply [the repair](authors-v2.patch) with `patch -p1 --fuzz=0`.
Regenerate the presentation with `python3 tools/build_archived_matching_games.py authors`.

BuildPlay deals the full deck to 3–5 players, requires a held rank for each
exact-card request, and scores four-card books until completion or 160
requests. The board groups suits by rank, distinguishes held and requestable
cards, shows the accepted request and its result, and labels a tied score as
a draw. [Bicycle rules](https://bicyclecards.com/how-to-play/authors) ·
[U.S. Games Systems rules compendium](https://www.usgamesinc.com/files/attachments/1527/The%20Game%20Of%20Authors%20Book_Sample.pdf#page=21)

### Authors v4

Export `ui.js`, `presentation.json` and `translations.json` from
[pinned v3](https://buildplay.fun/games/8a1e2afa-5445-4aea-a99d-ece1e5d35cde/versions/3)
as for v3. Apply [the repair](authors-v3.patch) with `patch -p1 --fuzz=0`.
Miss feedback describes the unfilled request. The turn heading or the end
screen describes what follows.

### Authors v5

Export `ui.js` from [pinned v4](https://buildplay.fun/games/8a1e2afa-5445-4aea-a99d-ece1e5d35cde/versions/4)
with a final LF. Apply [the repair](authors-v4.patch) with `patch -p1 --fuzz=0`.
Card and button artwork is passive so the overlapping request targets receive
pointer and touch input.

### Blackjack v10

Export [pinned v9](https://buildplay.fun/games/a51c6c5b-30f4-46b4-b061-0621ff598588/versions/9)
as `server.js` with a final LF. Apply [the repair](blackjack-v9-bet-bounds.patch) with
`patch -p1 --fuzz=0`.

The rules reject bets above the available chips, below the minimum, and fractional wagers. A stack below ten may still go all-in.

### Through the Ages v3

Export the [pinned v2](https://buildplay.fun/games/8b93b110-651c-4aea-bf7d-0c69f9480ec2/versions/2)
rules engine and reducer as `server.js` and `ui.js`, the rest of the
declarative package as `presentation.json`, and the translations excluding
synthesized English as `translations.json`. Export `game_ui_rules` as
`ui_instructions.txt` and take `unit_tests.json` from the v2 authoring package.
Use sorted two-space UTF-8 JSON, LF endings and one final LF per file.
Apply [the repair](through-the-ages-v2.patch) with `patch -p1 --fuzz=0`.
The standalone [authoring package](../declarative/through_the_ages.json)
contains the complete result.

The market shuffles six cards within each of three ages. The compact board
shows the active player, affordable cards, expected gather income, the
last action, recent cards and the endgame resource bonus.

BuildPlay uses a fixed four turns per player in each age, one action per
turn and 18 cards. The
[Czech Games Edition Code of Laws](https://manuals.plus/m/95f4964bdb255f89c5414f521d06bab76984e9edf7323ed5769d22ea919c9ebc)
documents the tabletop game's separate age decks, card row, action
budgets and culture scoring.

### King of New York v8

Export [pinned v7](https://buildplay.fun/games/62abade0-90f9-4e59-9673-9c3db6f60a3f/versions/7)
as `ui.js` with a final LF. Apply [the repair](king-of-new-york-v7-map-edges.patch) with
`patch -p1 --fuzz=0`.

Borough connections use the map origin in viewport space, so they align with the boroughs and stay clear of the header.

### Manhattan v2

Export [pinned v1](https://buildplay.fun/games/0e02654c-d0ab-4900-b9a6-bfd939f14557/versions/1)
as `server.js`, `ui.js`, `presentation.json` with the remaining portable UI
fields, `translations.json` without synthesized English, and `rules.txt` and
`ui_instructions.txt` from the corresponding game detail fields. Use the
[v1 authoring package](../declarative/manhattan.json) from commit `5c8ac55`
for `unit_tests.json`. Use sorted two-space UTF-8 JSON, LF endings and a
final LF per file. Apply [the repair](manhattan-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the renderer from
[its source](../declarative/manhattan_ui.js) with
`python3 tools/build_archived_panel_games.py manhattan`.

BuildPlay’s territory variant uses a connected three-by-three map, one action
per turn, and eight turns per player. The board shows legal placements and
attacks, the current player, scores, reserves, and the last action. A repelled
attack costs its source one unit. A successful attack keeps the existing
occupation rule. The [FoxMind rulebook](https://foxmind.com/wp-content/uploads/2019/10/Manhattan_Rules_Web.pdf)
describes the tabletop game with placement cards and skyscrapers.

### The Little Orchard

Export [pinned v1](https://buildplay.fun/games/9c58efaa-2b1e-42e8-976b-1f64002fd4a2/versions/1)
as `ui.js`, `presentation.json` with the remaining declarative package, and
`translations.json` without synthesized English. Use two-space sorted UTF-8
JSON, LF endings, and one final LF per file. Apply
[the repair](the-little-orchard-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the board from [its source](../declarative/the_little_orchard_ui.js)
with `python3 tools/build_archived_table_sheets.py the_little_orchard`.

The board shows the active player, die result, legal flowers, reveal, basket,
raven progress and cooperative outcome. Harvested flowers leave their slots
empty without shifting other cards. The
[HABA 3147 rulebook](https://data.borntobekids.fr/pictures/brands/haba/data_/3147-little-orchard-instruction-6s.pdf#page=2)
describes the one-to-four-player game and the two optional variants.

### Macao v2 and v3

Export [pinned v1](https://buildplay.fun/games/fc63596e-9368-4c79-93d8-238cac709805/versions/1)
as `ui.js`, `presentation.json` with the remaining declarative UI fields, and
`translations.json` without synthesized English. Use sorted two-space UTF-8
JSON with a final LF. Apply [the repair](macao-v1.patch) with
`patch -p1 --fuzz=0`. To obtain v3, apply the
[follow-up repair](macao-v2.patch) to the v2 reducer. Regenerate the
[authoring package](../declarative/macao.json) from
[its reducer](../declarative/macao_ui.js) with
`python3 tools/build_archived_dice_games.py macao`.

The board distinguishes a pending turn, a running total, a kept score and
a bust. It attributes the last die to its roller after handoff and shows
the final winner or draw. The displayed die has no tap action.
BuildPlay uses one round for two players, auto-keeps
exactly nine and ends equal scores in a draw. The
[Dice Game Depot rules](https://www.dicegamedepot.com/dice-n-games-blog/macao-dice-game-rules/)
describe the single-die objective and the traditional multi-round format.

### Michigan (Ascending Sequences) v2

Export the [pinned v1](https://buildplay.fun/games/6b0fdaac-438f-4c85-ad3f-6ab4b6dd1ed8/versions/1)
rules engine and reducer as `server.js` and `ui.js`, the rest of the declarative
package as `presentation.json`, and the translations excluding synthesized
English as `translations.json`. Use sorted two-space UTF-8 JSON with a final
LF per file. Apply [the repair](michigan-ascending-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the [authoring package](../declarative/michigan.json)
with `python3 tools/build_archived_trick_games.py michigan`.

The board shows the four suit tracks, the required rank, the last card,
both card counts and every card in the player's hand. Only playable cards
offer an action. The server checks sequence legality before awarding a win.
BuildPlay uses two seats, 26 cards per player, low aces, and no spare hand
or betting board. The last player to complete a run can lead any suit.
[Bicycle's Michigan rules](https://bicyclecards.com/how-to-play/michigan) and
[Pagat's rules and variants](https://www.pagat.com/stops/michigan.html) describe
the traditional stops mechanic and the differences between variants.

### Axis & Allies: D-Day v2

Export [pinned v1](https://buildplay.fun/games/67a7ea56-3f99-4c75-b323-57c9730b6cd8/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`. Export
`game_logic_rules` as `rules.txt` and `game_ui_rules` as `ui_instructions.txt`.
Use the v1 authoring contract for `unit_tests.json` and export `translations.json`
without synthesized English. Use sorted two-space UTF-8 JSON, LF endings, and
a final LF. Apply [axis-allies-d-day-v1.patch](axis-allies-d-day-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.

The compact map shows legal purchase sites, movement destinations, a combat
preview and the last accepted action. Allied landings are available on neutral
beaches. An Allied player reinforcing an owned beach pays the normal purchase
price. The server records wins and draws for free and staked matches.
BuildPlay's ten-zone, eight-round variant retains its IPC economy, deterministic
combat and immediate five-city victory.
[Publisher overview](https://renegadegamestudios.com/axis-allies-d-day/) ·
[Avalon Hill rulebook](https://www.axisandallies.org/wp-content/uploads/2011/12/Axis-Allies-D-Day.pdf).

### Brazilian Truco v2

Export [pinned v1](https://buildplay.fun/games/0e6247ef-586f-49d9-b73d-fc0e9c5df936/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`. Export
`game_logic_rules` as `rules.txt`, `game_ui_rules` as `ui_instructions.txt`,
and `translations.json` without synthesized English. Use sorted two-space
UTF-8 JSON, LF endings, and one final LF. Apply
[brazilian-truco-v1.patch](brazilian-truco-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
Regenerate the bundled reducer with
`python3 tools/build_archived_dealer_variants.py brazilian_truco`.

The table identifies teams, the actual acting seat, legal cards and raise
responses, the vira, and the results of tricks and hands. The same player
leads again after a tied trick. BuildPlay keeps duel and alternating-seat
partnership play, face-up cards, and the regular raise ladder at 11 points.
[Copag](https://wap.copag.com.br/a-copag/afinal-como-se-joga-o-truco-paulista) ·
[Pagat](https://www.pagat.com/put/truco_br.html).

### Blackjack (Dealer Duel) v2

Export [pinned v1](https://buildplay.fun/games/ce677104-8b5d-4b61-8b16-3e4045b31ab0/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export `game_logic_rules` and `game_ui_rules` as `rules.txt` and
`ui_instructions.txt`, and the two `tutorial_*` fields as `tutorial.json`
with keys `html` and `text`. Export `translations.json` without synthesized
English. Use sorted two-space UTF-8 JSON, LF endings, and a final LF. Apply
[blackjack-dealer-duel-v1.patch](blackjack-dealer-duel-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
Regenerate the bundled reducer with
`python3 tools/build_archived_card_tables.py blackjack_dealer_duel`.

The compact table identifies the Player and Dealer, marks the active seat,
shows the last action and explains the result. Reaching 21 passes control
to the Dealer. The single-deck, single-hand duel keeps its separate reveal
confirmation, automatic dealer draws below 17, and shared pot settlement.
[Bicycle Blackjack](https://bicyclecards.com/how-to-play/blackjack/) ·
[Massachusetts Gaming Commission rules](https://massgaming.com/wp-content/uploads/RULES-Blackjack-4-9-26.pdf).

### Sea Salt & Paper v2

Export [pinned v1](https://buildplay.fun/games/a403180c-f37c-44ca-a504-e0fcc494aec1/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_ui_rules` as
`ui_instructions.txt` and take `unit_tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/3f3260d/games/declarative/sea_salt_and_paper.json).
Use sorted two-space UTF-8 JSON, LF endings, and a final LF. Apply
[the repair](sea-salt-and-paper-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/sea_salt_and_paper.json)
from [the table reducer](../declarative/sea_salt_and_paper_ui.js) with
`python3 tools/build_archived_tactical_cards.py sea_salt_and_paper`.

The table names cards, highlights legal actions and shows round gains.
Players can review played pairs, the revealed Last Chance hand, and the cards
scored in the last round. An exhausted deck closes the round for zero points
even when a player can announce an ending or play a boat pair. BuildPlay keeps
its two-seat, 40-point variant with one duo per turn, ordinary mermaid scoring,
draws on equal totals and a 40-round cap.
[Bombyx rulebook](https://studiobombyx.com/assets/SSAP_rulebook_EN-3.pdf).

### Pretty Pretty Princess v2

Export [pinned v1](https://buildplay.fun/games/1cfa39a7-10a9-4b78-a423-873c77f580b1/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Export `game_ui_rules` as
`ui-instructions.txt`. Use sorted two-space UTF-8 JSON, LF endings, and one
final LF per file. Apply [the repair](pretty-pretty-princess-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
Regenerate the [authoring package](../declarative/pretty_pretty_princess.json)
with `python3 tools/build_archived_collection_games.py pretty_pretty_princess`.

The stacked player cards show the active seat, six-piece progress, and black
ring. The table names the most recent spinner result and shows the outcome.
BuildPlay uses a 2–4-player direct-spinner variant with per-player crowns and
black rings, automatic sparkle awards, a black-ring-only return, and a
400-spin draw. See [Hasbro's classic rules](https://assets-us-01.kc-usercontent.com/500e0a65-283d-00ef-33b2-7f1f20488fe2/eb82d848-c6cf-4125-9f7c-18aca1fdbfd2/E98260000_INST_PRETTY_PRETTY_PRINCESS_S21.pdf)
and [Winning Moves' board-game rules](https://winning-moves.com/images/PPP_Rules_2023.pdf).

### Labyrinth v2

Export [pinned v1](https://buildplay.fun/games/dc2e55be-db64-437f-aadc-b1a16e3efe4d/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_ui_rules`
as `ui_instructions.txt`. Use sorted two-space UTF-8 JSON, LF endings,
and a final LF. Apply [labyrinth-v1.patch](labyrinth-v1.patch) with
`patch -p1 --fuzz=0`. Rebuild the authoring package with
`python3 tools/build_labyrinth.py`.

The corridors render above the tile faces. Passive artwork leaves the
insertion and walking targets available to the player. The board groups
the spare tile and its rotation control, marks the blocked entrance and
reachable tiles, and shows the active player, last action, and winner.
BuildPlay uses the standard 7×7, 2–4-player, private ordered treasure race
with numbered treasures, fixed starting seats, and a return-home finish.
[Ravensburger rulebook](https://product-files.ravensburger.cloud/manuals/664586.pdf).

### Twenty-nine v2

Export [pinned v1](https://buildplay.fun/games/d540a603-fd0c-4c39-8821-2fb7436ca29f/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_ui_rules` as
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and one final LF
per file. Apply [the repair](twenty-nine-v1.patch) with `patch -p1 --fuzz=0`,
then restore `ui.js` to `declarative_ui.ui_code`. Regenerate the bundled
[reducer](../declarative/twenty_nine_ui.js) with
`python3 tools/build_archived_trick_games.py twenty_nine`.

The table shows the acting player, legal bids and cards, both partnerships'
points and tricks, the contract target, and the result of the previous trick.
After three opening passes the dealer's only legal bid is 15. BuildPlay uses
one four-player deal, bids from 15 through 29, a secret trump revealed by the
first player unable to follow suit, the Pair adjustment, and a last-trick point.
[Pagat](https://www.pagat.com/jass/29.html) ·
[Arkadium](https://support.arkadium.com/support/solutions/articles/44002863193--twenty-nine-how-to-play-tips-scoring)

### Clabber v4

Export [pinned v3](https://buildplay.fun/games/dc0ab525-18c5-4ee9-b538-bda87414fc74/versions/3)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_ui_rules` as
`ui-instructions.txt` and take `unit-tests.json` from the
[v3 authoring package](https://github.com/yoav-zibin/course/blob/697705f/games/declarative/clabber.json).
Use sorted two-space UTF-8 JSON and one final LF for JSON and instructions.
Normalize the exported `ui.js` to LF and preserve the bytes of `server.js`.
Apply [the repair](clabber-v3.patch)
with `patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.

The compact table identifies teams, legal bids and cards, the required play,
the last trick winner, and the points added at the end of a deal. The trump
ten ranks between the ace and king. BuildPlay keeps four fixed partnership
seats, the Evansville 24-card pack, two bidding rounds, automatic melds and
Bell, and the 500-point finish.
[Pagat’s rules from Evansville players](https://www.pagat.com/jass/clabber.html) ·
[Evansville Living](https://www.evansvilleliving.com/top-deck/).

### Poker Dice v2

Export [pinned v1](https://buildplay.fun/games/81b7807f-41b1-4755-8306-da4b0c754c9f/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui-instructions.txt` with a final LF. Use sorted two-space UTF-8 JSON with a
final LF and preserve the JavaScript line endings. Apply
[the repair](poker-dice-v1.patch) with `patch -p1 --fuzz=0` and restore
`ui.js` to `declarative_ui.ui_code`. Regenerate the
[authored package](../declarative/poker_dice.json) with
`python3 tools/build_archived_dice_games.py poker_dice`.

The board shows which dice will reroll, the current hand rank and both locked
hands. The computer locks a strong opening hand or a reply that already
wins. BuildPlay keeps one hand per player, the opening cap of three rolls,
the same roll budget for the reply as the opener used, and kicker tiebreaks.
[Smithsonian Store rules](https://www.smithsonianstore.com/product_images/uploaded_images/Game_Box_Instructions.pdf#page=9) ·
[PokerStars rules](https://www.pokerstars.com/poker/learn/news/is-it-yahtzee-is-it-poker-how-to-play-poker-dice/) ·
[Nordic Dice Games opener rule](https://nordicdicegames.com/games/poker-dice).

### Poker Dice v3

Export `declarative_ui.ui_code` from [pinned v2](https://buildplay.fun/games/81b7807f-41b1-4755-8306-da4b0c754c9f/versions/2)
as `ui.js`, preserving line endings. Apply [the repair](poker-dice-v2.patch)
with `patch -p1 --fuzz=0`, then restore `ui.js` to
`declarative_ui.ui_code`. Empty slots and dice that cannot be rerolled are
passive, including the locked hands. Regenerate the package with
`python3 tools/build_archived_dice_games.py poker_dice`.

### TZAAR v2

Export [pinned v1](https://buildplay.fun/games/bd55df1e-694c-42f1-a7af-50e1c60bbf53/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Save `game_ui_rules` as `ui-instructions.txt`.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](tzaar-v1-player-repair.patch) with `patch -p1 --fuzz=0` and restore
`ui.js` to `declarative_ui.ui_code`. The
[reducer source](../declarative/tzaar_ui.js) and board geometry in the
[authoring package](../declarative/tzaar.json) can be bundled again with
`python3 tools/build_archived_hex_stacks.py tzaar`.

The board distinguishes captures from friendly stacking, correctly counts
the three visible types, and shows why a match ended. The rules use the random
start with White's single opening capture. BuildPlay also explicitly ends the
game if a player covers their own last visible piece of a type.
[GIPF Project rules](https://www.gipf.com/tzaar/rules/rules.html) ·
[Rio Grande Games](https://www.riograndegames.com/games/tzaar/).

### TZAAR v3

Export `declarative_ui.ui_code` from [pinned v2](https://buildplay.fun/games/bd55df1e-694c-42f1-a7af-50e1c60bbf53/versions/2)
as `ui.js`, preserving line endings. Apply
[the repair](tzaar-v2-target-repair.patch) with `patch -p1 --fuzz=0` and
restore `ui.js` to `declarative_ui.ui_code`. The highlighted destinations
have a polygonal hit area with measurable browser bounds.

### Categories (Elimination) v2

Export [pinned v1](https://buildplay.fun/games/be3b907f-fe30-453b-a0c8-78ddafdca3cf/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `all-state-public.json`
with its visibility flag, and `ui-instructions.txt` from `game_ui_rules`.
Take `unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/0cc8b83/games/declarative/categories_elimination.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](categories-elimination-v1.patch) with `patch -p1 --fuzz=0` and
restore `ui.js` to `declarative_ui.ui_code`. Bundle the standalone reducer
again with `python3 tools/build_archived_word_games.py categories_elimination`.

The board shows all unused choices, identifies the acting seat and players
still in, and records who played or passed. Public-state pass-and-play skips
the device handoff. The rules retain the roster-selected letter and category,
the curated English word list, and untimed elimination by passing.
[Western DuPage Special Recreation Association rules](https://www.wdsra.com/pdfs/Pages/Games%20and%20Activities%20Manual%202017.pdf#page=168).

### Carrom v2

Export [pinned v1](https://buildplay.fun/games/fad182c0-2eb4-40d2-92c8-a799bad6f8ba/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui-instructions.txt` from `game_ui_rules`.
Take `unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/64632fd/games/declarative/carrom.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](carrom-v1-player-repair.patch) with `patch -p1 --fuzz=0` and
restore `ui.js` to `declarative_ui.ui_code`. Rebuild the presentation with
`python3 tools/build_carrom.py` after editing the
[reducer source](../declarative/carrom_ui.js).

The fixed center launch left the four pockets unreachable from the opening.
Shots can now start from empty non-corner cells of the home edge. The board
shows the active player, launch spots, aiming distances, the last shot, the
queen's status, and the final score. The 9×9 grid, straight pushes, next-shot
queen cover, scoring, and 200-turn limit remain the BuildPlay variant.
[International Carrom Federation laws](https://icf-media.beepworld.de/laws-of-carrom.htm).

### Flinch v2

Export [pinned v1](https://buildplay.fun/games/8686f021-da72-4be7-b177-5fa5cd9b84c5/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui-instructions.txt` and export the pinned authoring examples as
`unit-tests.json`. Use sorted two-space UTF-8 JSON with a final LF. Normalize
the JavaScript to LF and apply [the repair](flinch-v1.patch) with
`patch -p1 --fuzz=0`. Restore CRLF in `server.js` from its start through the
`// ---- end of kit ----` line, leaving the three new `const outcome`
lines as LF. Restore `ui.js` to
`declarative_ui.ui_code`. The bundled reducer prepends the English
string table as `SOURCE` to [the reducer source](../declarative/flinch_ui.js).

The compact table distinguishes building from setting a card aside, shows each
stock’s top card and remaining count, and reports the last action and final
result. This Classic-style variant keeps the 1–15 deck, 2–6 players, four shared
piles, four personal side piles, no Flinch challenge, and a limit of 30 turns
per player. The smallest stock determines the result at that limit.
[Winning Moves publisher rules](https://winning-moves.com/images/Flinch_Rules_2022.pdf)

### Flinch v3

Export `declarative_ui.ui_code` from
[pinned v2](https://buildplay.fun/games/8686f021-da72-4be7-b177-5fa5cd9b84c5/versions/2)
as `ui.js`. Apply [the repair](flinch-v2.patch) with
`patch -p1 --fuzz=0`, then restore `ui.js` to `declarative_ui.ui_code`.
Card art and empty slots explicitly disable legacy tap behavior. Legal card
and destination targets receive the input.

### Hunt the Thimble v2

Export [pinned v1](https://buildplay.fun/games/a8bafa72-ef23-4630-b773-1db6a5d8ff07/versions/1)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from the
remaining presentation fields, `translations.json` without synthesized English,
and `ui-instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8
JSON and a final LF. Apply [the repair](hunt-the-thimble-v1.patch) with
`patch -p1 --fuzz=0` and restore the UI code to the presentation.
Regenerate the [authoring package](../declarative/hunt_the_thimble.json)
from the [reducer](../declarative/hunt_the_thimble_ui.js) with
`python3 tools/build_hunt_the_thimble.py`.

The room fits in a narrower viewport, with numbered legal targets, written
temperature clues, the latest search, and the finder shown at the end.
The BuildPlay variant uses one randomly hidden thimble on a 5×4 grid and
one search per turn for two to four players. Clues use horizontal and
vertical steps. [National Folklore Collection](https://www.duchas.ie/en/cbes/5008845/4960628/5076929)
· [Oklahoma Ag in the Classroom rules](https://cdn.agclassroom.org/ok/lessons/lessons/games.pdf#page=6).

### Rams v2

Export [pinned v1](https://buildplay.fun/games/53502ff0-f38b-4d25-9b27-a4f4a437e4d1/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui-instructions.txt` with a final LF. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/adfa51938801ec2c73937aa63030132197033ebd/games/declarative/rams.json).
Use sorted two-space UTF-8 JSON with a final LF and preserve JavaScript line
endings. Apply [rams-v1.patch](rams-v1.patch) with
`patch -p1 --fuzz=0`. Restore `ui.js` to `declarative_ui.ui_code`.
Rebuild the [authoring package](../declarative/rams.json) with
`python3 tools/build_archived_trick_games.py rams`.

The compact table makes keeping the hand and swapping all five cards
separate actions. It shows the active seat, legal cards, trick counts and the
latest trick winner. The last trick stays on the table at the end of the deal.
BuildPlay uses the compulsory opening deal for three to five players, with
ace-high ranks, one blind swap, and a draw when the highest trick count is
shared. [David Parlett’s Penguin Book of Card Games](https://rexresearch1.com/CardGamesLibrary/PenguinBookCardGames.pdf#page=185).

### Connect Four v11 fall timing

Export the presentation code from
[pinned v10](https://buildplay.fun/games/e299b14e-480d-44f3-8132-74282a46cebc/versions/10)
as `ui.js` with LF endings and a final newline. Apply
[connect-four-v10-fall-timing.patch](connect-four-v10-fall-timing.patch)
with `patch -p1`. The drop path keeps its original endpoints and adjusts the
duration for each row according to the distance the disc falls.

### Ganjifa v2

Export [pinned v1](https://buildplay.fun/games/790952dc-98f6-4a64-9187-5aab21c0c337/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Save `game_ui_rules` as `ui-instructions.txt`.
Use sorted two-space UTF-8 JSON and one final LF in each file. Normalize
JavaScript line endings to LF before applying [the repair](ganjifa-v1.patch)
with `patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/ganjifa.json) with
`python3 tools/build_archived_trick_games.py ganjifa`.

BuildPlay plays one three-player daytime Mughal deal with a Surkh Mir
opening, deni and optional doubling, and 12-card and two-card endgame
rules. The game scores captured discs and recognizes shared first place.
The table shows legal disc counts on suit seals, which disc a hukm reply
requires, and the previous trick's winner alongside an automatic lead.
[IGNCA's Mughal deck and scoring account](https://ignca.gov.in/ganjifa-traditional-playing-cards-of-india/)
and [John McLeod's account of the lead and reply sequence](https://groups.google.com/g/rec.games.playing-cards/c/m3h8xA9rLh4).

### Bulls and Cows (Bulgarian) v2

Export [pinned v1](https://buildplay.fun/games/8d7471fa-fd7b-412c-9f81-c03dc6ab8112/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Save `game_ui_rules` as
`ui-instructions.txt`. Use sorted two-space UTF-8 JSON and a final LF per file.
Apply [the repair](bulls-and-cows-bulgarian-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
The packaged reducer prepends the English string table as `SOURCE` to
[the reducer source](../declarative/bulls_and_cows_bulgarian_ui.js).

The keypad prevents leading zeros and repeated digits. The board identifies
setup, turns, and the winner, gives both clue definitions, and keeps the codes
private until a player solves the opponent’s code. BuildPlay ends on the first
guess with four bulls.
[Technical University of Gabrovo rules](https://kst.tugab.bg/students/IvayloBelev/BullsAndCows/BullsAndCows.pdf#page=2) ·
[Netea’s two-player implementation](https://www.future.netea.bg/bulls-and-cows/).

### Bầu cua cá cọp v2

Export [pinned v1](https://buildplay.fun/games/84498279-b3de-4b48-9e56-d67af632fbb7/versions/1)
as `ui.js` and `presentation.json`, removing `ui_code` from the presentation
JSON. Export `translations.json` without synthesized English. Save
`game_logic_rules` and `game_ui_rules` as `rules.txt` and `ui-instructions.txt`.
Sort JSON keys and use two-space indentation, UTF-8, and a final LF in each file.
Apply [the repair](bau-cua-v1.patch) with `patch -p1 --fuzz=0` and restore
`ui.js` to `declarative_ui.ui_code`. Regenerate the authoring package with
`python3 tools/build_archived_dice_games.py bau_cua`.

The compact table shows legal stake adjustments, the draft total, the last
bettor, each staked symbol's score change, and the final result. BuildPlay
keeps its two-player variant with 20 starting points, eight turns each and
a limit of six virtual points per roll, at most three per symbol.
[Thanh Thùy Secondary School's account of the traditional game](https://thcsthanhthuy.xatamhung.edu.vn/giao-duc-trung-hoc-co-so/tro-choi-dan-gian-trong-ket-noi-duong-dai-113.html)
describes the six symbols and scoring from three dice.

For the v2 metadata follow-up, apply
[the description and tutorial repair](bau-cua-v2-metadata.patch) to the result
of the first patch. Export v1's `description` as `description.txt` with a final
LF, and export `tutorial_text` and `tutorial_html` as the `text` and `html`
fields of `tutorial.json` using the same JSON format. Keep the
`translations.json` produced by the first patch. The updated description and
tutorial explain the stake editor and its limits in every supported language.

### Crazy Eights v10 pending-card selection

Export `ui.js` from
[pinned v9](https://buildplay.fun/games/af765df8-d2c2-4074-959d-dbd1a6f0c621/versions/9).
Use LF endings, final newlines and sorted two-space UTF-8 JSON where applicable.
Apply [crazy-eights-v9-change-pending-card.patch](crazy-eights-v9-change-pending-card.patch) with `patch -p1`.
A pending eight can be replaced directly by another legal card before the player chooses its suit.

### Teen Patti v3 chip limits

Export `server.js`, `rules.txt` and `translations.json` from
[pinned v2](https://buildplay.fun/games/f2c58bf9-618b-4255-8319-887c4393903b/versions/2).
Use LF endings, final newlines and sorted two-space UTF-8 JSON where applicable.
Apply [teen-patti-v2-funded-bets.patch](teen-patti-v2-funded-bets.patch) with `patch -p1`.
Calls, raises and shows require sufficient chips. Seats below the next boot sit out, and the match settles early when fewer than two seats can fund another hand.

### Teen Patti v4 table and showdown

Export [pinned v3](https://buildplay.fun/games/f2c58bf9-618b-4255-8319-887c4393903b/versions/3)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, `rules.txt`,
`ui-instructions.txt`, `tutorial.json`, the seven submitted locales as
`translations.json`, and the existing authoring schemas and examples as
`unit-tests.json`. Normalize to LF with final newlines and sort JSON keys
with two-space UTF-8 indentation. Apply
[the repair](teen-patti-v3-table-and-showdown.patch) with `patch -p1 --fuzz=0`.

The table gives the current seat, priced actions, last action, and hand and
match results. A fold win keeps cards private, and comparisons show the
participating hands. An action-limit comparison can follow a fold. The
engine reports the terminal win or draw. A-2-3 ranks directly below A-K-Q
as in [Octro’s rules](https://tpf2.octrocdn.com/learn-teen-patti/index.html).
The existing seats, chip limits, and heads-up show variant are preserved.

### Bulls and Cows (Bulgarian) v3

Export [pinned v2](https://buildplay.fun/games/8d7471fa-fd7b-412c-9f81-c03dc6ab8112/versions/2)
using the same four files and formatting as the v2 repair. Apply
[bulls-and-cows-bulgarian-v2.patch](bulls-and-cows-bulgarian-v2.patch)
with `patch -p1 --fuzz=0`, then restore the resulting UI code.
Players can also type and review a code before confirming it. The latest
history page displays the four most recent guesses once four are available.

### Bingo v10 status line

Export `ui.js` from
[pinned v9](https://buildplay.fun/games/19caa9ef-9bcf-46c4-8d3f-02fd160f13a1/versions/9).
Use LF endings, final newlines and sorted two-space UTF-8 JSON where applicable.
Apply [bingo-v9-single-status.patch](bingo-v9-single-status.patch) with `patch -p1`.
Keep one accessible status banner and remove the overlapping duplicate label.

### Beggar-My-Neighbour v2

Export [pinned v1](https://buildplay.fun/games/24a7f114-8567-49ea-b4cf-e24481c8c991/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export the English rules and UI instructions as `rules.txt` and
`ui-instructions.txt`, the seven submitted locales as `translations.json`,
and the pinned authoring examples and schemas as `unit-tests.json`.
Use sorted, two-space UTF-8 JSON, trim trailing whitespace, and use LF
endings with a final newline. Apply [the repair](beggar-my-neighbour-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the repository package with
`python3 tools/build_archived_matching_games.py beggar_my_neighbour`.

The two-player deal, payment values, challenge reversals, pile order,
and 500-flip draw limit are preserved. The loss resolves when the next
required flip cannot happen. The table keeps the last card visible after
collection and identifies the turn, remaining payment, and pile recipient.
[Pagat's rules](https://www.pagat.com/war/beggar_my_neighbour.html).

### Dreidel v2

Export [pinned v1](https://buildplay.fun/games/b3fa5b4a-967d-40d7-8d3b-5154016f07d1/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without the synthesized English bundle. Use sorted two-space UTF-8 JSON and
LF endings with a final newline. Apply [the repair](dreidel-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the repository package with
`python3 tools/build_archived_dice_games.py dreidel`.

The compact board highlights the current player, makes the dreidel tappable
and retains the Spin button. It identifies the previous spinner, explains
each face, and shows the chip stacks and center pot. An external match ending
has its own status. The two-player, four-chip game still rounds Hei up and
refills the pot when empty. [Reform Judaism](https://reformjudaism.org/jewish-holidays/hanukkah/how-play-dreidel-traditional-game-plus-new-spin)
and the [Chabad of Contra Costa tournament rules](https://www.jewishcontracosta.com/templates/articlecco_cdo/aid/2388878/jewish/How-to-Play.htm)
document the face effects and variations in antes and elimination.

### Malaysian Checkers v2

Export [pinned v1](https://buildplay.fun/games/b195903b-4c87-4498-ad8a-f7556565ae26/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export the English rules and UI instructions as `rules.txt` and
`ui-instructions.txt` and the seven submitted locales as `translations.json`.
Use the pre-repair archive for `unit-tests.json`. Use sorted, two-space UTF-8
JSON and LF endings with a final newline. Apply
[the repair](malaysian-checkers-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the repository package with
`python3 tools/build_archived_chess_family.py malaysian_checkers`.

The active player and movable checkers are marked. Players can tap or drag
to centered landing targets, preview a chain, and review the last route,
captures and promotion. Checkers retain their identity when moved or crowned.
The 8×8 variant still allows backward captures by men, any complete capture
route, deferred removal, flying kings crowned on the final landing, and a
200-move draw. [FMJD variant survey](https://www.fmjd.org/downloads/variants/Checkers_families_and_rules_28-9-2018.pdf#page=16)
· [Lipandes' Dam Haji](https://play.google.com/store/apps/details?id=com.lipandes.game.damhaji).

### Would You Rather v3

Export [pinned v2](https://buildplay.fun/games/9d194cfb-928d-4d05-9327-a8db5fc1bc82/versions/2)
as `ui.js`, the rest of `declarative_ui` as `presentation.json`, and
`translations` excluding synthesized English as `translations.json`.
Use sorted two-space UTF-8 JSON, LF endings and one final LF per file.
Apply [the repair](would-you-rather-v2.patch) with `patch -p1 --fuzz=0`.
The [v3 authoring package](https://github.com/yoav-zibin/course/blob/530e856ca0ca37d92599948e239dc6e7b1310989/games/declarative/would_you_rather.json) contains the complete result.

Both choices stay visible to players and spectators, with tap targets only for
the current voter. The ballot shows vote progress, keeps choices private until
the reveal and explains point awards beside the named results. The final board
shows the winner or shared win with final scores and the last round's results.
The existing six-round, 3–4-player majority-scoring variant follows the
private voting and majority scoring seen in [Spin Master's published variant](https://www.youtube.com/watch?v=cY8y_CoYSOE).

### Would You Rather v4

Export [pinned v3](https://buildplay.fun/games/9d194cfb-928d-4d05-9327-a8db5fc1bc82/versions/3)
as `ui.js`, the rest of `declarative_ui` as `presentation.json`, and
`translations` excluding synthesized English as `translations.json`.
Use sorted two-space UTF-8 JSON, LF endings and one final LF per file.
Apply [the repair](would-you-rather-v3.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/would_you_rather.json) contains the complete result.

Long score captions and round tallies wrap, with more room for localized
instructions and shared-win announcements at phone widths.

### Chicken Cha Cha Cha v2

Export [pinned v1](https://buildplay.fun/games/ffb18e5f-01ee-44f4-9390-fa586ebebfb3/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without the synthesized English bundle, and `ui-instructions.txt`.
Export `unit-tests.json` from the v1 authoring package at `5c8ac55`.
Use sorted two-space UTF-8 JSON, trim trailing whitespace and use LF endings
with a final newline. Apply [the repair](chicken-cha-cha-cha-v1.patch) with
`patch -p1 --fuzz=0`. The [authoring package](../declarative/chicken_cha_cha_cha.json)
contains the complete result.

BuildPlay's 2–4-player dice race uses two chickens per player and a 12-space
track. Passing 12 counts as finishing. Landing on an intermediate square sends
every rival there back to start. The repair aligns the legal action with the
numbered chicken, previews the destination and shows each roll, bump and finish
on one board. The [Rio Grande Games rulebook](https://www.riograndegames.com/wp-content/uploads/2013/02/Chicken-Cha-Cha-Cha.pdf)
documents the tabletop memory and feather-stealing game.

### Uno v14 pile captions

Export the presentation code from
[pinned v13](https://buildplay.fun/games/b167b753-0bde-4ce8-960b-063b658bcce4/versions/13)
as `ui.js` with LF endings and a final newline. Apply
[uno-v13-pile-captions.patch](uno-v13-pile-captions.patch) with `patch -p1`.
Keep the pile and color captions below the card outlines and preserve a
separate line for the turn direction.

### Samba v2

Export [pinned v1](https://buildplay.fun/games/5de7dcd7-97a0-41fa-a376-b4b84686d714/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Save the English rules and instructions as `rules.txt` and
`ui-instructions.txt`, and the submitted locales as `translations.json`
without synthesized English. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/696fb33/games/declarative/samba.json).
Use sorted two-space UTF-8 JSON, LF endings and a final newline per file.
Apply [the repair](samba-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
[authoring package](../declarative/samba.json) with
`python3 tools/build_archived_rummy_games.py samba`.

The table shows legal draws, highlights cards that can form or extend a meld,
and records the latest action. It shows each seat's public meld points during
play and the final scores at the end. Suited runs close at seven, and eights
count for ten points. BuildPlay retains the individual 2–4-player round,
ten-card hands, top-discard pickup, its flat 500-point meld bonus and the
75-action limit. [Pagat's three-deck Samba rules](https://www.pagat.com/rummy/samba.html)
describe the traditional runs and card values. The
[Samba League of America](https://www.sambaleagueofamerica.com/for-canasta-players.html)
describes Modern and Super Samba.

### Tablut v2

Export [pinned v1](https://buildplay.fun/games/35fd4f95-d470-412b-9cba-f6c394e13ffd/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules`. Take `unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac5574b67ed43e013dc2f1f6e22cf2b7dacda/games/declarative/tablut.json).
Use LF endings, sorted two-space UTF-8 JSON, and a final newline for each file.
Apply [tablut-v1.patch](tablut-v1.patch) with `patch -p1 --fuzz=0` and
retain the remaining import fields. Regenerate the shared tafl board with
`python3 tools/build_archived_tafl_games.py tablut`.

BuildPlay uses a 9×9 corner-escape variant with an armed king, a four-sided
king capture, and a 160-move cap. The board identifies the side to move,
highlights selectable pieces and legal destinations, and shows the last slide,
captures, and the reason the game ended. Getting the king to a corner resolves
any captures made by that slide. Immobilizing the other side on move 160
wins the match. [Masters Traditional Games rules](https://www.mastersofgames.com/rules/tablut-rules.htm) ·
[World Tafl Federation historical rules](https://aagenielsen.dk/tafl_rules.php)

### Monopoly Deal v2

Export [pinned v1](https://buildplay.fun/games/fc905885-1fd7-4af2-bc1e-fcee79b0c9b7/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export the seven submitted locales as `translations.json` and
`game_ui_rules` as `ui-instructions.txt`. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/108b126/games/declarative/monopoly_deal.json).
Use sorted two-space UTF-8 JSON, LF endings, and a final newline.
Apply [the repair](monopoly-deal-v1-player-repair.patch) with `patch -p1 --fuzz=0`.
Rebuild the authoring package with
`python3 tools/build_archived_collection_cards.py monopoly_deal`.

BuildPlay uses 52 cards and one optional play per turn for two to four players.
Rent comes from rivals’ banks, and Sly Deal can take from a completed group.
Two cards are drawn before the player chooses, including on the first turn.
The final draw leaves its player a turn before scoring by sets and bank totals.
The table highlights legal cards and theft targets and explains the latest
play and final result. [Hasbro's rules](https://instructions.hasbro.com/en-us/instruction/monopoly-deal-card-game)
document the five-card deal, draw-before-play order and three-set objective.

### Conflict of Heroes v2

Export [pinned v1](https://buildplay.fun/games/da40fe81-42a6-4347-8a7e-e75026cbffc3/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export the seven submitted locales as `translations.json` and `game_ui_rules`
as `ui-instructions.txt`. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/conflict_of_heroes.json).
Use sorted two-space UTF-8 JSON, LF endings, and a final newline.
Apply [the repair](conflict-of-heroes-v1-player-repair.patch) with
`patch -p1 --fuzz=0`. The [authoring package](../declarative/conflict_of_heroes.json)
contains the complete candidate. The readable sources are
[the board reducer](../declarative/conflict_of_heroes_ui.js) and
[the game adapter](../declarative/conflict_of_heroes_server.js), which follows the
shared JavaScript engines in the package.

BuildPlay's two-player 4×4 variant uses three units per army, orthogonal
moves, deterministic strength comparisons, and a 30-action limit. The board
shows legal units and destinations, the active player, each army's remaining
strength, the latest exchange, and why the match ended. The
[Academy Games rulebooks](https://www.academygames.com/pages/conflict-of-heroes-resources)
describe the publisher's scenario-based hex game.

### Russian Draughts v2

Export [pinned v1](https://buildplay.fun/games/73b50fa7-4dfa-4da1-9871-d45dd68722ce/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export `game_ui_rules` as `ui-instructions.txt` and the seven submitted
locales as `translations.json`. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac55/games/declarative/russian_draughts.json).
Use sorted two-space UTF-8 JSON, LF endings, and a final newline.
Apply [the repair](russian-draughts-v1.patch) with `patch -p1 --fuzz=0`.
Rebuild the [authoring package](../declarative/russian_draughts.json) with
`python3 tools/build_archived_chess_family.py russian_draughts`.

The board marks playable checkers, centers tap and drag targets, previews
forced jumps and crowning, and shows the last move and reason the match
ended. Stable checker IDs let the renderer animate the accepted route.
Russian Draughts uses twelve checkers per side on an 8×8 board, compulsory
captures in both directions, a choice of complete capture routes, deferred
removal, and immediate promotion during a capture. BuildPlay uses its
published 200-move draw limit.
[International Draughts Federation rules](https://idf64.org/rules-of-the-game/) ·
[Estonian Draughts Federation code](https://www.kabeliit.ee/uploads/info/EKL64_2016.pdf)

### Italian Draughts v3

Export [pinned v2](https://buildplay.fun/games/e6f41d60-2813-44d4-aa7b-3d8526b5a1cb/versions/2)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export `game_logic_rules` as `rules.txt`, `game_ui_rules` as
`ui-instructions.txt`, and the seven submitted locales as `translations.json`.
Take `unit-tests.json` from the [v2 authoring package](https://github.com/yoav-zibin/course/blob/ea930f2/games/declarative/italian_draughts.json).
Use sorted two-space UTF-8 JSON, trim trailing whitespace and use LF endings
with a final newline. Apply [the repair](italian-draughts-v2.patch) with
`patch -p1 --fuzz=0`. Rebuild the authoring package with
`python3 tools/build_archived_chess_family.py italian_draughts`.

The board has the dark right-hand corner and 1–32 numbering. Men capture
forward and the server applies the full sequence of capture priorities.
The board identifies the active side, outlines legal pieces, previews
multi-jumps, and explains captures, promotion and results. The digital
game retains its 200-move draw. [Federazione Italiana Dama official rules](https://www.fid.it/regolamenti/capo1.htm)

### Masterpiece v2

Export [pinned v1](https://buildplay.fun/games/ec7697e2-ef0d-4c51-b41f-fa942e2b7f89/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export `game_ui_rules` as `ui-instructions.txt` and the seven submitted
locales as `translations.json`. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/53d9aa3/games/declarative/masterpiece.json).
Use sorted two-space UTF-8 JSON, trim trailing whitespace, and use LF endings
with a final newline. Apply [the repair](masterpiece-v1-player-repair.patch)
with `patch -p1 --fuzz=0`. The bundled server code ends with
[the Masterpiece rules adapter](../declarative/masterpiece_server.js), and
the presentation embeds [the reducer](../declarative/masterpiece_ui.js).

The auction table shows the active bidder, the public bid count, the most
recent sale, and each player's cash, art value, and total. The final table
uses the same totals to highlight the winners. BuildPlay retains its six
sealed-bid lots, two to four players, 12 starting coins, bids from zero to
four, and earliest-bidder tiebreak. The boxed game uses a track and open
bidding, and both versions score cash plus painting value.
[Parker Brothers rules](https://www.gamecatalog.org/rules/ParkerBros_Masterpiece_c1970_qu.pdf)

### Mafia v2

Export [pinned v1](https://buildplay.fun/games/d17d70f4-afa1-413e-aeef-6c79b02da294/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Export `game_logic_rules`, `game_ui_rules`
and `tutorial_text` as `rules.txt`, `ui-instructions.txt` and `tutorial.txt`.
Use sorted two-space UTF-8 JSON, LF endings and a final newline. Apply
[the repair](mafia-v1.patch) with `patch -p1 --fuzz=0`. Rebuild the authored
reducer with `python3 tools/build_archived_roles.py mafia`.

BuildPlay uses one Mafia, one Detective and two Villagers. Every living player
takes a private night turn, including a ready action for Villagers. Day votes
eliminate the unique plurality leader and tied leaders survive. The Mafia wins
at parity. The compact board names the active player, labels legal actions,
shows the public vote and dawn results, and reveals the roles at the end.
[Dimma Davidoff's original Mafia rules](https://gusandco.net/wp-content/uploads/2021/04/The-Original-Mafia-Rules-1.pdf)
document the core day and night structure. [Cornell's Mafia activity](https://scl.cornell.edu/sub/sites/scl/files/downloads/basic_page/Group%20Teambuilding%20Games%20and%20Initiatives%20.pdf#page=43)
documents the Detective role. The [UC Berkeley experimental rules](https://escholarship.org/content/qt77s0r5cd/qt77s0r5cd.pdf#page=67)
use parity.

### Dominion: Menagerie v2

Export [pinned v1](https://buildplay.fun/games/4c94c0b7-c7ec-4ffa-8327-bc76be04dd14/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, the retained authoring
`unit_tests.json`, and `game_logic_rules` and `game_ui_rules` as
`rules.txt` and `ui_instructions.txt`. Use sorted two-space UTF-8 JSON and
a final LF per file. Apply [the repair](dominion-menagerie-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` as `declarative_ui.ui_code`.

The table groups identical cards, highlights legal buys and plays, and shows
prices, stock, the active player, the last action, and final scores. The
computer can buy Camel Train early, played Actions stay out of reshuffles
until cleanup, and new shuffles use the match random stream. The Horse reserve
is excluded from the three-pile ending. BuildPlay uses a fixed market for two
to four players, automatic treasure, simplified Horse, Camel Train, and Way
effects, and a 30-turn limit per player.
[Rio Grande Games’ Menagerie rules](https://www.riograndegames.com/wp-content/uploads/2020/01/Dominion-Menagerie-Rules.pdf#page=1) ·
[Base Dominion rules](https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2nd.pdf)

### Couch of Power v2

Export [pinned v1](https://buildplay.fun/games/af159f4e-a6a7-4835-9fe0-f84f5bb62b4e/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `game_ui_rules`
as `ui-instructions.txt`. Use `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/d2a5c20e4fc367dcd583155d1c9e41d6ba65f2ee/games/declarative/couch_of_power.json).
Use sorted two-space UTF-8 JSON, LF endings and a final newline. Apply
[the repair](couch-of-power-v1.patch) with `patch -p1 --fuzz=0` and
restore `ui.js` to `declarative_ui.ui_code` in the
[authoring package](../declarative/couch_of_power.json).

BuildPlay uses a two- to four-player card draft. Take one of eight seats
each turn, add three points for each complete pair, and share the top
score on a tie. Column letters identify pairs without relying on colour,
and the board shows the active player, legal picks, the last claim, card
owners and the score breakdown. The computer counts the full pair bonus
when choosing a card. [Ultimate Camp Resource](https://ultimatecampresource.com/ice-breakers/name-games/four-on-the-couch/)
and [Penn State’s printable instructions](https://bpb-us-e1.wpmucdn.com/sites.psu.edu/dist/8/138840/files/2021/09/Four-on-the-Couch-Printable-Instructions.pdf#page=1)
document the traditional names-and-seating game that shares the title.

### Dunsany's chess v2

Export [pinned v1](https://buildplay.fun/games/fa71a87f-73ce-48c8-8edf-497346f8f229/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules` and `ui-instructions.txt` from `game_ui_rules`.
Use `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/b166337000139f38d9ee9716d7327a70210c6f03/games/declarative/dunsanys_chess.json).
Use sorted two-space UTF-8 JSON, LF endings and a final newline. Apply
[the repair](dunsanys-chess-v1.patch) with `patch -p1 --fuzz=0` and
restore `ui.js` to `declarative_ui.ui_code` in the
[authoring package](../declarative/dunsanys_chess.json).

BuildPlay starts with White to move and gives Black a full chess army and
White 32 pawns. White wins by checkmate and Black by taking every white
piece. The board marks movable pieces, destinations, check and the last
move, and reports why the match ended. Repetition counts an en passant
target only if a legal capture exists. [Green Chess rules](https://greenchess.net/rules.php?v=dunsany) ·
[Historical account](https://www.dieschwalbe.de/hefte/schwalbe_201_Juni_2003.pdf#page=26) ·
[FIDE Laws of Chess](https://handbook.fide.com/chapter/E012023)

### Mariage v2

Export [pinned v1](https://buildplay.fun/games/eee27630-a296-42a5-9a75-6b82ce46d697/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, the seven submitted
locales as `translations.json`, and `game_ui_rules` as `ui-instructions.txt`.
Use sorted two-space UTF-8 JSON, LF endings and a final newline. Apply
[the repair](mariage-v1.patch) with `patch -p1 --fuzz=0`. Rebuild the
authored reducer with `python3 tools/build_archived_trick_games.py mariage`.

The table shows total points, the current trump upcard, valid plays, trick
winners and the final result. Select a meld once, then tap a card to lead.
BuildPlay uses a single 32-card deal for two players, a 101-point target,
a 40-point trump amour before any marriage, and strict suit and trump
obligations once the stock runs out. Historical sources record several
variants and differ in how they score amour and complete a deal.
[Historical Mariagespiel rules](https://storage.lib.uchicago.edu/pres/2015/pres2015-0997.pdf#page=106)
· [David Parlett's Penguin Book of Card Games](https://rexresearch1.com/CardGamesLibrary/PenguinBookCardGames.pdf#page=378)

### Trekort v2

Export [pinned v1](https://buildplay.fun/games/45aa4ac2-08ec-4600-a92e-572126f798dc/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`
from `game_ui_rules`. Use sorted, two-space UTF-8 JSON and one final LF per file.
Apply [the repair](trekort-v1.patch) with `patch -p1 --fuzz=0`. Rebuild the
authored reducer with `python3 tools/build_archived_trick_games.py trekort`.

BuildPlay uses a single 36-card hand for two players. Both declare play or
pass. If both play, the most tricks wins. The two-active-player second-lead
rule requires a high trump when held, with ace then king taking precedence.
The deal now gives each player two cards, then one, before turning up trump.
The table shows declarations, legal-card prompts, the previous trick and
the reason a hand ended without play.
[Historical account of Danish play](https://www.tommeruparkiv.dk/wp-content/uploads/2020/10/A-Christensens-Fynske-Boenders-Liv.pdf#page=86)
· [Historical rules summary](https://en.wikipedia.org/wiki/Trekort#Rules)

For v3, export `ui.js` from [pinned v2](https://buildplay.fun/games/45aa4ac2-08ec-4600-a92e-572126f798dc/versions/2)
with one final LF and apply [the v2 repair](trekort-v2.patch). Cards and
highlights are passive graphics. Only the server-authorized card targets
and declaration buttons are announced as actions.

### Laurel Chariots v2

Export [pinned v1](https://buildplay.fun/games/25c93f3a-a172-4738-b10f-a0a3bd778c29/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`ui-instructions.txt` from `game_ui_rules`, and `translations.json` without
synthesized English. Use sorted two-space UTF-8 JSON, LF endings, and a final
newline. Apply [the repair](laurel-chariots-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.
Regenerate the [authoring package](../declarative/laurel_chariots.json) with
`python3 tools/build_archived_race_adventures.py --game laurel_chariots`.

The shared circuit blocks cars on the same physical square across laps.
The separate starting grid, legal-card and destination buttons, driver
markers and race feedback show how to move and who finished. BuildPlay keeps
one three-lap race for two to six drivers, its own track and race order, a
discard on a blocked turn, and its lap-one-or-two salute.
[English Ave Caesar rulebook](https://goblins.net/files/downloads/AveCaesar_rulesENG.PDF#page=2)

### Go 19×19 v3

Export the presentation code from
[pinned v2](https://buildplay.fun/games/6b62ede2-20dd-4ffc-a44f-da9dd2fbfa4c/versions/2)
as `ui.js` and apply [the action-row repair](go-19-19-v2-stable-controls.patch)
with `patch -p1 --fuzz=0`. The playing and scoring action rows keep their
space while a player is waiting, with all actions disabled until legal.

### Go 19×19 v4

Export [pinned v3](https://buildplay.fun/games/6b62ede2-20dd-4ffc-a44f-da9dd2fbfa4c/versions/3)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Export the rules and instructions as `rules.txt` and `ui-instructions.txt`,
the tutorial as `tutorial.json` with `text` and `html`, and the submitted
locales as `translations.json` without synthesized English. Use sorted
two-space UTF-8 JSON and one trailing LF per file. Apply
[`go-19-19-v3-player-repair.patch`](go-19-19-v3-player-repair.patch) with
`patch -p1 --fuzz=0`. The [authoring package](../declarative/go_19.json)
is generated by `python -m game_platform.tools.build_declarative_go`.

The board highlights legal intersections, identifies the player to move,
and shows placements, captures, passes and scoring decisions. Tap a stone
to mark or restore its group during score review. The computer resumes
play when a proposed score marks its stones dead. The 19×19 variant keeps
Black first, no self-capture, positional superko, area scoring, 7.5 komi
for White, and mutual score agreement after two passes.
[British Go Association rules comparison][go-bga] ·
[Tromp–Farnebäck positional superko definition][go-superko]

### Alemungula v2

Export [pinned v1](https://buildplay.fun/games/46855787-e445-4cde-8cc7-82866d5d7e4c/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, the seven
submitted locales as `translations.json`, and the description and rules as
`description.txt` and `rules.txt`. Use `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/b61ac5cf6ec9215ef987ba8d5aa33a89377f2089/games/declarative/alemungula.json).
Use sorted two-space UTF-8 JSON, LF endings and a final newline. Apply
[the repair](alemungula-v1.patch) with `patch -p1 --fuzz=0`. Rebuild the
authored board with `python3 tools/build_archived_mancala_games.py alemungula`.

BuildPlay uses four rows with three seeds per pit, relay sowing, facing-pit
captures from the inner row, and a 360-turn limit. The board identifies the
active player, centers the legal tap targets, marks the last sowing and
capture, and displays the scores after the final sweep. The computer checks
the swept totals before choosing a finishing move. The traditional Wetawit
game uses two rows with five stones per pit, single-lap sowing and captures
of two or four. [Pankhurst bibliography](https://richardpankhurst.wordpress.com/bibliography/)
· [Rules and recorded games](https://mancala.fandom.com/wiki/Alemungula)

### Dunsany's chess v3

Apply [the presentation repair](dunsanys-chess-v2.patch) to `ui.js`
from [pinned v2](https://buildplay.fun/games/fa71a87f-73ce-48c8-8edf-497346f8f229/versions/2).
The Portal exposes only legal source and destination targets as board
buttons. Pieces, dots and highlights are passive.

### Era Weavers v3

Export the reducer from [pinned v2](https://buildplay.fun/games/6cc7f076-1e28-4362-9a78-dc321ba2d359/versions/2)
as `ui.js`, the remaining declarative package as `presentation.json`, the
seven authored locales as `translations.json` and `game_ui_rules` as
`ui_instructions.txt`. Use sorted two-space UTF-8 JSON and a final newline.
Apply [the repair](era-weavers-v2.patch) with `patch -p1 --fuzz=0`. Run
`python3 games/mobile_rewrites/build.py era_weavers` in the configured
Python environment to regenerate the [bundle](../declarative/era_weavers.json).

The compact timeline identifies the current year, the active seat, the gaps
where a written event can be placed, the placement result and the final scores.
Era Weavers keeps its two- to four-player competitive format. Correct placements
earn two points, and the highest score wins at nine events or 14 turns.
The catalog identifies [Ben Robbins’s Microscope](https://lamemage.itch.io/microscope)
as the inspiration for inventing and placing events across a shared history.

### Axis & Allies: Europe v2

Export [pinned v1](https://buildplay.fun/games/34ecc38e-7a41-4611-a29d-9f11692c4cdf/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`. Export
`game_logic_rules` as `rules.txt`, `game_ui_rules` as `ui_instructions.txt`,
and the seven submitted locales as `translations.json`. Use the v1
authoring contract for `unit_tests.json`. Use sorted two-space UTF-8 JSON, LF
endings, and a final newline. Apply
[the repair](axis-allies-europe-v1.patch) with `patch -p1 --fuzz=0` and restore
`ui.js` to `declarative_ui.ui_code`.

The board highlights legal purchase sites, origins and destinations. It
shows attack forecasts, the last accepted action, capital counts and the
reason the match ended. Wins and draws are recorded in the Portal outcome.
BuildPlay uses an individual two-capital victory, strength by unit count,
and an eight-round or 200-action limit on its simplified 12-territory map.
[Hasbro instructions](https://instructions.hasbro.com/en-us/instruction/axis-and-allies-europe) ·
[Avalon Hill 1999 rulebook](https://www.axisandallies.org/wp-content/uploads/2011/12/Axis-Allies-Europe-1999.pdf).

### Here Comes an Old Soldier from Botany Bay v2

Export [pinned v1](https://buildplay.fun/games/52ac432d-0aaa-46e1-8bf5-0bab93a6f845/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Export `unit_tests` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/b7ab9c0/games/declarative/here_comes_an_old_soldier_from_botany_bay.json)
as `unit-tests.json`. Use sorted two-space UTF-8 JSON, LF endings, and one
final newline. Apply [the repair](here-comes-an-old-soldier-from-botany-bay-v1.patch)
with `patch -p1 --fuzz=0` and put `ui.js` back in `declarative_ui.ui_code`.

The five letter targets fit on one row. The board identifies the active
player, shows recall versus add phases and reports accepted taps and
eliminations. Views expose recall progress and the latest addition. At
seven letters the rules report a win for all surviving players. BuildPlay
keeps its two- to four-player growing chant. The traditional children's
game uses spoken replies and forbidden words, with regional variations
recorded by [Alice Gomme](https://electricscotland.com/kids/traditionalgames02gommuoft.pdf#page=36)
and [Dorothy Canfield and the Lucases](https://www.gutenberg.org/files/31186/31186-h/31186-h.htm).


### Hexapawn v2

Export [pinned v1](https://buildplay.fun/games/5acc0ca6-95d1-4be2-b353-74a5fe4c0e2c/versions/1)
as `ui.js`, `server.js`, `ui-instructions.txt`, and `presentation.json`
without `ui_code`. Export the seven authored translations as `translations.json`
and copy `unit_tests` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/b7ab9c0ba4e34dced96bb28e229c7d5f7e4cf1e8/games/declarative/hexapawn.json)
to `unit_tests.json`. Use sorted two-space UTF-8 JSON and one final LF per file.
Apply [hexapawn-v1.patch](hexapawn-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the checked-in package with `python3 tools/build_archived_abstract_games.py hexapawn`.

The board centers legal tap targets, distinguishes advances from captures,
and keeps the last move visible on replay or reconnect. It names the winner and
the reason the round ended. It preserves the 3×3 rules from
[Martin Gardner's account](https://www.cs.tufts.edu/comp/150FP/archive/martin-gardner/matchbox-game-learner.pdf#page=5),
with red moving first toward the top and blue toward the bottom.

### For Sale v2

Export [pinned v1](https://buildplay.fun/games/ce8cf242-f89f-43dc-89e6-b8de8add3861/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`.
Save its English text as `rules.txt` and `ui-instructions.txt` and its
non-English translations as `translations.json`. Take `unit-tests.json` from
the [v1 authoring package](https://github.com/yoav-zibin/course/blob/696fb33/games/declarative/for_sale.json).
Use sorted two-space UTF-8 JSON with LF endings and a final newline per file.
Apply [the repair](for-sale-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
[authoring package](../declarative/for_sale.json) with
`python3 tools/build_archived_auction_games.py for_sale`.

The board shows the legal bid range, the price and property on a pass, the
last purchases, and the properties and checks revealed in a sale. Players
with equal final totals compare the cash they kept from the auction, as in
the [Eagle-Gryphon rulebook](https://www.gameplace.link/tabletop/multi/For_Sale/Rules.pdf)
and the [IELLO rulebook](https://iellogames.com/wp-content/uploads/2020/07/For-Sale_Rulebook_EN_V2.pdf).
BuildPlay retains the Eagle-Gryphon setup for 3–6 players, public running
balances, and private sale choices submitted in seat order.

### Black Peter v2

Export [pinned v1](https://buildplay.fun/games/fe3b5df9-2d01-452f-b30a-7d07ed708994/versions/1)
as `ui.js`, `server.js`, and `presentation.json` without `ui_code`.
Save its English rules and instructions as `rules.txt` and
`ui-instructions.txt` and its seven non-English translations as
`translations.json`. Export `unit_tests` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/d92176f/games/declarative/black_peter.json)
as `unit-tests.json`. Use sorted two-space UTF-8 JSON, LF endings, and one
final newline per file. Apply [the repair](black-peter-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the checked-in presentation with
`python3 tools/build_archived_matching_games.py black_peter`.

The board puts the offered hand first, highlights legal face-down cards, and
shows whose turn it is, whether the last draw made a pair, and how the game
ended. The rules report a draw if the 160-draw limit is reached with more
than one hand still in play. BuildPlay uses a 51-card deck without the queen
of clubs, discards pairs by rank, and makes the final queen holder the sole
loser. The blind-draw and matching rules follow the same pattern as
[ASS Altenburger](https://www.spielkarten.com/spielregeln/schwarzer-peter/)
and [Ravensburger](https://www.ravensburger.de/spielanleitungen/ecm/Spielanleitungen/27180%20anl%201325394.pdf#page=12).

### Psychiatrist v2

Export [pinned v1](https://buildplay.fun/games/43de8707-65f5-4f75-bdba-bfaaebf51912/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, and `translations.json`
without synthesized English. Use sorted two-space UTF-8 JSON and a final LF.
Apply [the repair](psychiatrist-v1.patch) with `patch -p1 --fuzz=0` and put
`ui.js` back in `declarative_ui.ui_code`. Regenerate the authoring package
with `python3 tools/build_archived_party_games.py psychiatrist`.

The board names the voting and guessing turns, shows secret-vote progress
and the viewer's own recorded vote, and reveals the guess, tally and points
after each round. BuildPlay uses a two-option majority guess, two rounds per
player, and two points for a correct guess or a tied vote. The
[University of Northern Iowa activity guide](https://union.uni.edu/involvement/student-leadership-team-building-activities)
describes the traditional hidden-pattern party game.

### Black Peter v3

Apply [the repair](black-peter-v2.patch) to `ui.js` from
[pinned v2](https://buildplay.fun/games/fe3b5df9-2d01-452f-b30a-7d07ed708994/versions/2).
Card artwork is passive, leaving each offered card's draw target as the
only interactive element at that position. Regenerate the presentation
with `python3 tools/build_archived_matching_games.py black_peter`.

### Barbut v2

Export [pinned v1](https://buildplay.fun/games/52ce3d15-d2df-4de8-be8e-7b8f07169b31/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and
`ui-instructions.txt` from `game_ui_rules`. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/2911aea/games/declarative/barbut.json).
Use sorted two-space UTF-8 JSON with a final newline. Apply
[the repair](barbut-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
[authoring package](../declarative/barbut.json) with
`python3 tools/build_archived_dice_games.py barbut`.

The two-player match goes to three round wins. A neutral throw only passes
the dice, and the winner of each settled round starts the next one. Vari
reverses wins and losses for one throw. The board names the roller and shows
whether the throw passed the dice, awarded a point to the roller, or awarded
one to the opponent. The final scoreboard gives the match winner.
[365 Games instructions](https://www.kmart.com.au/wcsstore/Kmart/pdfs/43383603_Manual.pdf#page=10) ·
[King’s Resort combinations](https://kings-resort.com/news/new-at-kings-barbut) ·
[Vari rules](https://pedia.games/en/games/barbut)

### Bisca v2

Export [pinned v1](https://buildplay.fun/games/53fcf84d-b6e5-4af2-b17e-417e378f0944/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`ui-instructions.txt` from `game_ui_rules`, and `translations.json` without
synthesized English. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/75f5d88/games/declarative/bisca.json).
Use sorted two-space UTF-8 JSON and LF endings. Apply [the repair](bisca-v1.patch)
with `patch -p1 --fuzz=0`. Regenerate the authoring package with
`python3 tools/build_archived_trick_games.py bisca`.

The board shows the active action, match points, stock and trump, and both
the current and last completed trick. It reveals deal points at the end of
each deal. The two-player match reports its winning seat when a player
reaches four game points. BuildPlay retains three-card play for two or four
players, counterclockwise draws, and partnership scoring for four.
[Pagat's Bisca rules](https://www.pagat.com/aceten/bisca.html) ·
[Suecaria's Bisca rules](https://suecaria.com/bisca)

### Plakoto v3

Export [pinned v2](https://buildplay.fun/games/24aa11f7-a666-43aa-a5eb-390e8a3f8498/versions/2)
as `server.js`, `ui.js`, `presentation.json` (declarative UI without `ui_code`),
`rules.txt`, `ui_instructions.txt`, and `translations.json` without synthesized
English. Export the v2 authoring examples and schemas as `unit_tests.json`.
Use sorted two-space UTF-8 JSON and LF endings with one trailing newline.
Apply [the repair](plakoto-v2.patch) with `patch -p1 --fuzz=0`. The complete
[authoring package](../declarative/plakoto.json) embeds the
[rules engine](../declarative/plakoto_server.js) and [reducer](../declarative/plakoto_ui.js).

BuildPlay retains single-game play with an automatic roll, Ivory first, and
opposite routes. Legal moves use the maximum playable dice, including on
doubles. A pinned checker still counts for oversized bear-off. A mother
pin wins once the pinning player clears their own starting point, and
two pinned mothers draw. The board shows legal sources and destinations,
remaining dice, pin and release feedback, the last move, and the end reason.
[Backgammon Galore](https://www.bkgm.com/variants/Plakoto.html) ·
[Three Mountain Games](https://threemountaingames.com/backgammon-variant-plakoto/)

### Pirate’s Cove v2

Export [pinned v1](https://buildplay.fun/games/bd03a42c-e3ad-4c5a-87cd-2c0a49d8ff5b/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`.
Use `unit_tests` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/c539dd2/games/declarative/pirates_cove.json)
as `unit-tests.json`. Use sorted two-space UTF-8 JSON with a final newline.
Trim trailing whitespace from the end of each JavaScript file before adding
one final newline. Apply [the repair](pirates-cove-v1.patch) with
`patch -p1 --fuzz=0`.

The [authoring package](../declarative/pirates_cove.json) embeds the
[track reducer](../declarative/pirates_cove_ui.js). BuildPlay uses a
two-to-four-player dice race with one ship per player. Squares 6 and 10
redirect ships to 8, a rival on the final landing square goes back to Start,
a 6 earns another turn, and reaching or passing 14 wins. The
[Days of Wonder rulebook](https://cdn.svc.asmodee.net/production-daysofwonder/uploads/2024/07/pc_rules_en.pdf)
describes the 12-month fame game of the same name.

### The Princes of Florence v2

Export [pinned v1](https://buildplay.fun/games/a0f64b9f-4a1f-4043-a488-075da32fcb0c/versions/1)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`,
`translations.json` without synthesized English, and `ui-instructions.txt`.
Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/cad8985/games/declarative/princes_of_florence.json).
Use sorted two-space UTF-8 JSON and LF endings with one final newline.
Apply [the repair](princes-of-florence-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/princes_of_florence.json) embeds the
[auction rules](../declarative/princes_of_florence_server.js) and
[board reducer](../declarative/princes_of_florence_ui.js).

BuildPlay uses a two-to-four-player, seven-round variant with one lot per
round. Its estates score matching types and leftover florins. The board
shows lot values, current bids, previous actions and auction settlements.
The [Rio Grande rulebook](https://www.riograndegames.com/wp-content/uploads/2013/02/The-Princes-of-Florence-Rules.pdf)
describes the tabletop edition with an auction phase and an action phase.

### Tablanet v2

Export [pinned v1](https://buildplay.fun/games/61ad178e-ded1-4435-b04b-fc789a15cb75/versions/1)
as `ui.js`, `presentation.json` without `ui_code`, `translations.json` without
synthesized English, and `ui-instructions.txt` from `game_ui_rules`. Use LF
endings, sorted two-space UTF-8 JSON, and final newlines. Apply
[tablanet-v1.patch](tablanet-v1.patch) with `patch -p1` and retain the other
authoring fields. Regenerate the package with
`python3 tools/build_archived_pile_games.py tablanet`.

[Pagat’s Serbian Tablić rules](https://www.pagat.com/fishing/tablic.html)
describe optional captures of disjoint matching groups, card values, tablas,
and scoring. BuildPlay plays a single 52-card deal for two players. The repair
centers tap areas, highlights cards that can belong to a capture, keeps the
whole table accessible by paging, and displays the last play and final scores.

For v3, export `ui.js` from
[pinned v2](https://buildplay.fun/games/61ad178e-ded1-4435-b04b-fc789a15cb75/versions/2)
and apply [tablanet-v2.patch](tablanet-v2.patch) with `patch -p1`. The board
routes taps through the card targets and fits the full table into read-only views.

## Russian Fortress Chess

Export `declarative_ui.ui_code` from
[pinned v1](https://buildplay.fun/games/62379433-e59a-4e1b-b3b8-19e8179a1d81/versions/1)
as `ui.js` and apply [the presentation patch](russian-fortress-chess-v1.patch)
with `patch -p1`. The full declarative source in
[`russian_fortress_chess.json`](../declarative/russian_fortress_chess.json)
also carries the marker geometry and translated prompts. V2 identifies the
active army and reserve, highlights selectable pieces and larger destination
markers, displays the last action and the paired armies, and replaces a stale
turn prompt when the match ends outside the game rules.

The rules retain the Russian partnership game with permanent elimination on
checkmate. BuildPlay's reconstruction keeps its documented wall, promotion
and draw conventions. See [Ludii’s board and reconstruction](https://ludii.games/details.php?keyword=Russian+Fortress+Chess)
and [Georgi Markov’s comparison with Petrov’s historical rules](https://www.academia.edu/82329604/The_role_of_the_dice_in_board_games_history).

### Chinese Dominoes: Tien Gow v4

Export [pinned v3](https://buildplay.fun/games/4aa8b9c1-c484-49c2-b3c8-10daf806e7b7/versions/3)
as `server.js`, `ui.js`, `presentation.json` without `ui_code`, and
`translations.json` without synthesized English. Use LF endings with one
trailing newline and sorted two-space UTF-8 JSON. Apply
[the repair](tien-gow-v3.patch) with `patch -p1 --fuzz=0`. The complete
[authoring package](../declarative/tien_gow.json) retains the other fields.

The board highlights legal lead continuations and face-up replies, prompts for
the required count, and marks the active seat and winning tiles. The final trick
and its settlement remain visible through the next deal until the new lead.
The four-hand BuildPlay variant keeps Gee Joon, final-singleton forfeits, banker
doubling, and its existing bonuses. See [Pagat's Tien Gow rules](https://www.pagat.com/domino/trick/tiengow.html)
and the [Online Domino Games rules](https://www.onlinedominogames.com/tien-gow).

### Axis & Allies: Pacific v2

Export [pinned v1](https://buildplay.fun/games/6def41d5-f3f7-416e-bbfe-18be4e70ab33/versions/1)
as `server.js`, `ui.js`, and `presentation.json` without `ui_code`. Export
`game_logic_rules` as `rules.txt`, `game_ui_rules` as `ui_instructions.txt`,
the seven submitted locales as `translations.json`, and the v1 authoring
contract as `unit_tests.json`. Use sorted two-space UTF-8 JSON, LF endings,
and a final newline. Apply [the repair](axis-allies-pacific-v1.patch) with
`patch -p1 --fuzz=0` and restore `ui.js` to `declarative_ui.ui_code`.

BuildPlay uses a simplified 12-territory map for two to four players, with
combat decided by unit count, an immediate individual victory for controlling
two capitals, and scoring after eight rounds or 200 actions. The board
highlights purchase sites and movement destinations, previews combat, records
the latest action, and shows capital counts and why the match ended. The game
reports wins and draws to the Portal.
[Hasbro instructions](https://instructions.hasbro.com/en-us/instruction/axis-and-allies-pacific) ·
[Avalon Hill 2001 rulebook](https://assets-us-01.kc-usercontent.com/500e0a65-283d-00ef-33b2-7f1f20488fe2/7ac13a0b-6513-4675-ba51-49d464e0f1ff/9b4612b9be4c44eef4a06b02844ca8d9.pdf#page=9).

For v3, export `all_state_public` from
[pinned v2](https://buildplay.fun/games/6def41d5-f3f7-416e-bbfe-18be4e70ab33/versions/2)
as `all_state_public.json` with a final LF. Apply
[the visibility repair](axis-allies-pacific-v2.patch) with `patch -p1 --fuzz=0`.
Every seat and spectator already receives the full board. New pass-and-play
matches can advance turns without a private-hand screen.

### Dominion: Hinterlands v2

Export [pinned v1](https://buildplay.fun/games/173e5e9b-081e-446d-87c3-e1d506c1475c/versions/1).
Use `server_code` as `server.js`, `declarative_ui.ui_code` as `ui.js`,
and the rest of `declarative_ui` as `presentation.json`. Use the stored
import's `unit_tests` as `unit-tests.json` and translations without
synthesized English as `translations.json`. Export `game_logic_rules`
and `game_ui_rules` as `rules.txt` and `ui-instructions.txt`.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](dominion-hinterlands-v1.patch) with `patch -p1 --fuzz=0`.

The fixed eight-pile variant keeps automatic treasure spending, the
simplified Border Village effects, immediate supply endings and the
30-turn-per-player cap. Played Villages stay in play until cleanup, and
all shuffles use match randomness. The compact board shows legal moves,
prices, remaining cards, the latest card action and bonus, and the result.
[Rio Grande Games first-edition Hinterlands rules](https://www.riograndegames.com/wp-content/uploads/2013/02/Dominion-Hinterlands-Rules.pdf) ·
[Dominion base rules](https://www.riograndegames.com/wp-content/uploads/2016/09/Dominion2E.pdf)

### Keltis v2

Export [pinned v1](https://buildplay.fun/games/13d92634-a43b-4cc6-ac31-a3518bb2da05/versions/1)
as `server.js`, `ui.js` from `declarative_ui.ui_code`, and
`presentation.json` from the other presentation fields. Export
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui-instructions.txt` from `game_ui_rules`. Take
`unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/696fb339/games/declarative/keltis.json).
Use sorted two-space UTF-8 JSON with LF line endings and one final newline.
Apply [the repair](keltis-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/keltis.json) with
`python3 tools/build_archived_hand_games.py keltis`.

The 2–4-player BuildPlay variant uses automatic stock draws and doubles the
first path. The compact table distinguishes legal plays from discard-only
cards, identifies the active seat, and shows the latest action, each path's
direction and points, and the match result. The rules offer no moves after
the match ends.
[KOSMOS product page](https://www.kosmos.de/products/keltis) ·
[KOSMOS original rulebook](https://brettspiele-report.de/images/keltis/Spielregel_Keltis.pdf)

### Doppelkopf v2

Export [pinned v1](https://buildplay.fun/games/a3628672-4987-4257-af67-d3d238ab3e65/versions/1).
Use `server_code` as `server.js`, `declarative_ui.ui_code` as `ui.js`,
and the rest of `declarative_ui` as `presentation.json`. Use the seven
submitted locales as `translations.json` and export `game_logic_rules`
and `game_ui_rules` as `rules.txt` and `ui-instructions.txt`. Take
`unit-tests.json` from the [v1 authoring package](../declarative/doppelkopf.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](doppelkopf-v1-trump-and-table.patch) with `patch -p1 --fuzz=0`.

Both heart tens count as trump when following and when deciding the winner.
The compact table centers legal touch targets over the cards and shows the
active seat, led suit or trump, last trick and final team scores. BuildPlay
keeps one 48-card deal, private teams based on the club queens, a silent solo
for the holder of both queens, and Kontra winning at 120–120. See
[the DDV tournament rulebook](https://doko-verband.de/wp-content/uploads/2026/04/Turnierspielregeln-Stand-2026-02-21.pdf),
sections 2.3–2.4, 4.4, 5.2–5.3 and 7.1.

For v3, export `declarative_ui.ui_code` from
[pinned v2](https://buildplay.fun/games/a3628672-4987-4257-af67-d3d238ab3e65/versions/2)
as `ui.js`. Apply [the card interaction repair](doppelkopf-v2-card-actions.patch)
with `patch -p1 --fuzz=0`. Legal cards receive the tap directly. The
highlight and cards outside the legal set are inert.

### Niagara v2

Export [pinned v1](https://buildplay.fun/games/7ae651a2-56d3-4c09-93ba-f29c28d4e9ad/versions/1).
Use `server_code` as `server.js`, `declarative_ui.ui_code` as `ui.js`,
the remaining presentation as `presentation.json`, and translations
without synthesized English as `translations.json`. Export
`game_logic_rules` and `game_ui_rules` as `rules.txt` and
`ui-instructions.txt`. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/5e9abc00/games/declarative/niagara.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](niagara-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the bundled reducer with
`python3 tools/build_archived_race_adventures.py --game niagara`.

The 3–5-player game retains sequential secret commitments, alternating
fork flow, and shared wins at the end of the round. Players choose a
paddle, canoe, destination, and any cargo option directly. The board
shows the latest public action, current, cargo, banked gems and winners.
Players who lost both canoes must spend a banked gem on a replacement
if they have one. [Zoch Verlag rulebook](https://www.zoch-verlag.com/zoch_en/categories/family-games/niagara-601124900-en.html#downloads)

### Mall Madness v2

Export [pinned v1](https://buildplay.fun/games/ce513239-33eb-4e95-a164-2d12e622e4be/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`
and `presentation.json` from the remaining presentation fields. Export the
seven submitted locales as `translations.json` and `game_ui_rules` as
`ui-instructions.txt`. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/15434c11/games/declarative/mall_madness.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](mall-madness-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the bundled reducer with
`python3 tools/build_archived_path_games.py mall_madness`.

The 2–4-player BuildPlay variant keeps its three-item lists, 16-space loop,
automatic purchases and 300-turn scoring. Completing a list after passing
the entrance requires another return. Completing it at the entrance itself
can still win. The compact board shows shopping progress, who rolls next,
the last roll and purchase, and how the game ended.
[Hasbro's 2020 instructions](https://instructions.hasbro.com/en-us/instruction/Mall-Madness-Electronic-Shopping-Spree-Board-Game-for-Kids-Ages-9-and-Up)
describe the tabletop game's six-item shopping race and return to parking.

### Gonnect v2

Export [pinned v1](https://buildplay.fun/games/42977447-e304-458d-9570-f9d898f99d21/versions/1).
Use `declarative_ui.ui_code` as `ui.js`, the remaining presentation as
`presentation.json`, translations without synthesized English as
`translations.json`, and `game_ui_rules` as `ui-instructions.txt`.
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](gonnect-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
bundled reducer with `python3 tools/build_archived_stone_games.py gonnect`.

Legal intersections have visible dots and centered tap areas. The board
shows the colour to move, capture totals, the latest placement and the
outcome, with rings on a winning connection. The 13×13 BuildPlay variant
uses fixed starting colours, positional superko and a 600-move capture
tiebreak. [João Pedro Neto’s rules](https://jpneto.github.io/world_abstract_games/gonnect.htm) ·
[Nestorgames rulebook](https://nestorgames.com/rulebooks/GONNECT_JP.pdf)

For v3, export `ui.js` and `presentation.json` from
[pinned v2](https://buildplay.fun/games/42977447-e304-458d-9570-f9d898f99d21/versions/2).
Apply [the tap-target repair](gonnect-v2.patch) with `patch -p1 --fuzz=0`.
Each dot is drawn by its tap target. Stones and outcome markers are inert.

### Omega Chess v2

Export [pinned v1](https://buildplay.fun/games/69fbdf94-8703-4467-8ee8-a0bf1b14d6cd/versions/1).
Use `server_code` as `server.js`, `declarative_ui.ui_code` as `ui.js`,
the remaining presentation as `presentation.json`, the seven submitted
locales as `translations.json`, and `game_ui_rules` as `ui-instructions.txt`.
Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/50f9dcd1/games/declarative/omega_chess.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](omega-chess-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the authoring package with
`python3 tools/build_archived_chess_family.py omega_chess`.

The board puts White at the bottom and uses the Omega Chess square names.
Legal pieces and destinations are marked, with centered tap areas. The
board shows the side to move, previous move, check, and the reason the
game ended. A move can give check or checkmate. The king stays on the board.
The published BuildPlay variant keeps the Champion's single square diagonal
step, two-square pawn openings, no castling or en passant, and the 160
half-move cap. See the [Omega Chess rules](https://www.omegachess.com/rules)
for the 104-square standard variant.

### Auf Achse v2

Export [pinned v1](https://buildplay.fun/games/ebd5eecd-6291-40b1-89f3-d30a104019f0/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
`presentation.json` from the rest of `declarative_ui`, `translations.json`
without synthesized English, `rules.txt` from `game_logic_rules`, and
`ui-instructions.txt` from `game_ui_rules`. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/6cb92793/games/declarative/auf_achse.json).
Use sorted two-space UTF-8 JSON, normalize line endings to LF, and add one
final LF to each file. Apply [the repair](auf-achse-v1.patch) with
`patch -p1 --fuzz=0`. The [v2 authoring package](../declarative/auf_achse.json)
embeds [the reducer](../declarative/auf_achse_ui.js).

The BuildPlay variant keeps its 2–4-player dice race to space 16, with
shortcuts, a delay, bumps back to start, and extra rolls on six. The board
highlights the actual destination after road effects and shows the last
roll and drive, current player, and winner.
[Schmidt Spiele rulebook](https://www.schmidtspiele.de/files/Produkte/4/49090%20-%20Auf%20Achse/Auf_Achse49090D.pdf)

### Lines of Action v2

Export [pinned v1](https://buildplay.fun/games/740ddeda-e7b1-4303-807b-154d6a4fd682/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
`presentation.json` from the remaining presentation fields, and
`translations.json` without synthesized English. Export `game_logic_rules`
as `rules.txt` and `game_ui_rules` as `ui-instructions.txt`. Take
`unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/8c99f858/games/declarative/lines_of_action.json).
Use sorted two-space UTF-8 JSON with LF line endings and one final LF per
file. Apply [the repair](lines-of-action-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the [authoring package](../declarative/lines_of_action.json)
with `python3 tools/build_archived_abstract_games.py lines_of_action`.

The 8×8 BuildPlay game keeps mover priority on simultaneous connection,
loss when blocked, and a 200-ply draw. Centered tap areas match the marked
pieces and destinations. The board shows the side to move, distinguishes
captures, and records the latest move and reason for the result.
[International Computer Games Association rules](https://icga.org/icga/games/Loa/) ·
[Mind Sports Olympiad rules](https://mindsportsolympiad.com/product/lines-of-action-wc/)

### Chicago v2

Export [pinned v1](https://buildplay.fun/games/646b085d-c0ff-40e8-bd5e-5f07391c5b81/versions/1)
as `server.js`, `ui.js` from `declarative_ui.ui_code`, and
`presentation.json` from the remaining presentation fields. Export
`translations.json` without synthesized English, `rules.txt` from
`game_logic_rules`, and `ui-instructions.txt` from `game_ui_rules`.
Take `unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/8c99f858/games/declarative/chicago.json).
Use sorted two-space UTF-8 JSON and one final LF per file.
Apply [the repair](chicago-v1.patch) with `patch -p1 --fuzz=0`.
The [authoring package](../declarative/chicago.json) embeds the
[reducer](../declarative/chicago_ui.js) via
`python3 tools/build_archived_trick_games.py chicago`.

The 2–4-player BuildPlay variant uses one deal, three poker awards, no trumps,
and a five-point bonus for the fifth trick. The compact board shows the current
phase, legal cards, exchanges, the latest poker award, and the winner and
cards of the last completed trick. Running out of stock now shuffles the
previous discards before dealing replacements.
[Pagat rules](https://www.pagat.com/last/chicago.html) ·
[Poker-SM tournament rules](https://pokersm.com/wp-content/uploads/2025/06/chicago-regler-juni-2025.pdf)

### Go-Stop v2

Export [pinned v1](https://buildplay.fun/games/f7f283e4-c640-4ad5-8f6e-fd12a26b5eee/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
and `presentation.json` from the rest of `declarative_ui`. Export
`game_ui_rules` as `ui-instructions.txt` and `translations.json` without
synthesized English. Use sorted two-space UTF-8 JSON and one final LF in
every file. Apply [the repair](go-stop-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the reducer in the [authoring package](../declarative/go_stop.json)
with `python3 tools/build_archived_capture_tables.py go_stop`.

BuildPlay plays one two-player Matgo round with a seven-point goal, no jokers,
and a high-score finish when the cards run out. The compact board guides
hand and stock pair choices, shows captures and junk transfers, and explains
the round result with both scoring breakdowns and the settled points. A
turn that captures two stacks credits the junk bonus for both stacks.
[Pagat's scoring and capture rules](https://www.pagat.com/fishing/gostop.html) ·
[National Folk Museum of Korea](https://folkency.nfm.go.kr/en/topic/detail/1648)


### Mini Bulls and Cows v2

Export [pinned v1](https://buildplay.fun/games/f919521f-7714-486e-b16b-7db87b26e2be/versions/1)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from the
remaining presentation, `translations.json` without synthesized English,
`rules.txt` from `game_logic_rules`, and `ui-instructions.txt` from
`game_ui_rules`. Use `tutorial.json` from the `tutorial` object in the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/696fb339/games/declarative/mini_bulls_and_cows.json).
Use sorted two-space UTF-8 JSON and one final LF in each file. Apply
[the repair](mini-bulls-and-cows-v1.patch) with `patch -p1 --fuzz=0`.

The shared-code variant supports 2–4 players and eight guesses per player.
The board displays whose turn it is and offers a keypad with distinct digits,
undo, and a Guess action that becomes available after the third digit.
Public guesses are shown newest first with named bull and cow columns. The
final screen shows the winner or draw and reveals the code.
[Usborne's three-digit rules](https://usborne.com/media/usborne/activity_sheet/file/b/u/bull_and_cows_game_activity_sheet.pdf)

### Mini Bulls and Cows v3

Apply [the follow-up repair](mini-bulls-and-cows-v2.patch) to `ui.js` from
[pinned v2](https://buildplay.fun/games/f919521f-7714-486e-b16b-7db87b26e2be/versions/2).
The tap area fill is transparent so the renderer preserves the contrast of
the digit and action labels.
Regenerate the embedded reducer in the
[authoring package](../declarative/mini_bulls_and_cows.json) with
`python3 tools/build_archived_guess_games.py mini_bulls_and_cows`.

### Mini Bulls and Cows v4

Export `ui.js`, `presentation.json` and `translations.json` from
[pinned v3](https://buildplay.fun/games/f919521f-7714-486e-b16b-7db87b26e2be/versions/3)
as for v2. Apply [the repair](mini-bulls-and-cows-v3.patch)
with `patch -p1 --fuzz=0`. The board distinguishes resignation and timeout
from a draw and reveals the code only when play reaches a rules-defined ending.

### Pay Day v2

Export [pinned v1](https://buildplay.fun/games/84ceb253-0227-47ad-8256-747eccb3e782/versions/1)
as `server.js`, `ui.js` from `declarative_ui.ui_code`, and
`presentation.json` from the other presentation fields. Export
`translations.json` without synthesized English, `all_state_public.json`
from the public-state flag, and `ui-instructions.txt` from `game_ui_rules`.
Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/696fb339/games/declarative/pay_day.json).
Use sorted two-space UTF-8 JSON and one final LF for each file. Apply
[the repair](pay-day-v1.patch) with `patch -p1 --fuzz=0`.
Regenerate the presentation in the [authoring package](../declarative/pay_day.json)
with `python3 tools/build_archived_path_games.py pay_day`.

BuildPlay keeps its one-month 2–4-player variant with fixed calendar events,
automatic deals, the $15 salary and a highest-cash finish. The board names the
next player, shows the last die roll and cash effect, and distinguishes normal
results from interruptions. All balances, positions and completed rolls are
public, so local play can advance directly to the next seat.
[Winning Moves Classic Edition rules](https://winning-moves.com/images/PAYDAYRULES-SQ-2014.pdf)

### Imperial v1

Apply [the repair](imperial-v1.patch) to the archived v1 scripts with
`patch -p1 --fuzz=0`. The [authoring package](../declarative/imperial.json)
also contains the board geometry, translations, public-state setting and updated
test contract. Regenerate the embedded scripts with
`python3 tools/build_archived_economy_atlas.py imperial`.

BuildPlay's 2–4-player variant uses four powers, eight regions and four rounds.
Players earn bank interest and score cash plus bond value. The new market shows
bond ownership and interest. The map highlights legal moves and the board states
the last action and the final scores. Computer players prioritize scoring bonds.
[Rio Grande Games rules](https://www.riograndegames.com/wp-content/uploads/2013/02/Imperial-Rules.pdf)

### Imperial v2

Apply [the follow-up repair](imperial-v2.patch) with `patch -p1 --fuzz=0`.
The board artwork declares no interactive actions so that clicks and taps
reach the legal action targets below it.

### Progressive Chess v2

Export [pinned v1](https://buildplay.fun/games/f30b4335-8f6a-4767-85c7-4f5cae876fe5/versions/1)
as `server.js` and `ui.js` from `server_code` and `declarative_ui.ui_code`.
Apply [the repair](progressive-chess-v1.patch) with `patch -p1 --fuzz=0`.
Take the presentation, rules, translations and example payloads from
[the authoring package](../declarative/progressive_chess.json). Regenerate the
embedded scripts with `python3 tools/build_archived_chess_family.py progressive_chess`.

BuildPlay uses the Italian last-move check rule, with temporary self-check
inside a series, a forced mid-series pass, and a 400-move draw limit. Mate and
stalemate now depend on the side that must move next. En passant is available
on the first move of a series for qualifying pawns from the previous series.
The board marks legal pieces and destinations, shows progress through the
series, and gives explicit pass, promotion, check and result feedback.
[Variant Chess tournament rules](https://www.mayhematics.com/s/iprog.htm)
· [Learn and Master Progressive Chess](https://zalozba.fri.uni-lj.si/guid2017.pdf)

### Sette e mezzo, six-round duel, v2

Export [pinned v1](https://buildplay.fun/games/1c610f80-5823-4bc4-9da7-39e4de02b671/versions/1)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from the other
presentation fields, `translations.json` without synthesized English, and
`ui-instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON and
one final LF in each file. Apply [the repair](sette-e-mezzo-duel-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the embedded reducer in the
[authoring package](../declarative/sette_e_mezzo.json) with
`python3 tools/build_archived_card_tables.py sette_e_mezzo`.

This variant alternates the bank over six rounds with two players. Two-card
7½ breaks a tie with a longer 7½, and the banker wins other equal totals.
The table labels the active hand, keeps the last round result visible after
the redeal, and shows the locked total when a player stands with the wild king.
[Pagat rules](https://www.pagat.com/banking/sette_e_mezzo.html) ·
[Sisal rulebook](https://www.sisal.it/content/dam/new-dam/italy/canali/sisal-it/doc-pdf/giochi-di-carte/regolamenti-giochi/setteemezzo.pdf#page=4)

### Remigio v2

Export [pinned v1](https://buildplay.fun/games/e1f8080e-23e3-42ef-a910-e1367eb8cb75/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
`presentation.json` from the remaining presentation fields, and
`translations.json` without synthesized English. Use `game_logic_rules`
and `game_ui_rules` for `rules.txt` and `ui-instructions.txt`. Take
`unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/2d24815346f3b0bb34462081a2106486ce142fd1/games/declarative/remigio.json).
Use sorted two-space UTF-8 JSON and one final LF in each file. Apply
[the repair](remigio-v1.patch) with `patch -p1 --fuzz=0`. Rebuild the
[authoring package](../declarative/remigio.json) with
`python3 tools/build_archived_rummy_games.py remigio`.

BuildPlay plays a single deal for two to four players with two decks and
four jokers. Players close with ten cards in sets or suited runs, with
aces high or low and at least two natural cards per meld. The repair
recognizes complete ace-low runs, allows any legal closing discard,
reveals the winner's ten cards, and makes both piles and the current
turn actionable and visible on a compact table.
[Fournier's rules](https://www.nhfournier.es/en/como-jugar/remigio/) ·
[Ludoteka's rules](https://www.ludoteka.com/games/remigio/rules)

### Annan shogi v2

Export [pinned v1](https://buildplay.fun/games/f7fba4e2-5a2b-444d-af93-85de49f40400/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
`presentation.json` from the remaining presentation fields, and
`translations.json` without synthesized English. Use `game_logic_rules`
and `game_ui_rules` for `rules.txt` and `ui-instructions.txt`. Take
`unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/3c7e8133781f486fa85f7579d7d6af070079838c/games/declarative/annan_shogi.json).
Use sorted two-space UTF-8 JSON with one final LF, and preserve the exported
JavaScript line endings. Apply [the repair](annan-shogi-v1.patch) with
`patch -p1 --fuzz=0`. Rebuild the embedded sources with
`python3 tools/build_archived_shogi_games.py annan_shogi`.

For v3, export `ui.js` from the [pinned v2 presentation](https://buildplay.fun/games/f7fba4e2-5a2b-444d-af93-85de49f40400/versions/2)
and apply [the v2 repair](annan-shogi-v2.patch). The board reports the selected
piece to the host, so clearing the selection also clears the host's pending action.

The game advances the rook- and bishop-file pawns at setup, borrows the
adjacent friendly piece's own movement, allows far-rank drops and optional
promotion, and applies the same-file pawn restriction only to drops. Pawn
drops that give immediate mate remain illegal. Fourfold repetition and the
150-ply limit draw. The board distinguishes both sides, marks legal sources
and destinations, shows the supporting piece, and reports check, the latest
move, and the result.
[Lishogi Annan rules](https://lishogi.org/variant/annanshogi) ·
[Japan Shogi Association base rules](https://www.shogi.or.jp/match/taikyoku_rules/)

### Choboichi v2

Export [pinned v1](https://buildplay.fun/games/e1cdf77b-5d3d-41f7-8698-a5d033da6914/versions/1)
as `server.js`, `ui.js` from `declarative_ui.ui_code`, and `presentation.json`
from the remaining presentation fields. Export `translations.json` without
synthesized English and `ui-instructions.txt` from `game_ui_rules`. Take
`unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/3c7e8133781f486fa85f7579d7d6af070079838c/games/declarative/choboichi.json).
Use sorted two-space UTF-8 JSON and one final LF for every file. Apply
[the repair](choboichi-v1.patch) with `patch -p1 --fuzz=0`. Regenerate the
bundled game source with `python3 tools/build_archived_dice_games.py choboichi`.

BuildPlay's two-player variant gives each player eight turns and starts them
at 20 virtual points. A correct single-die prediction earns four times the
stake in net points, and a miss loses the stake. Higher final score wins.
Players review their selected stake and face before rolling. The board shows
the last player, wager, die, and net score change. The rules use the platform's
per-move randomness and record the final round as eight.
[Dice Saloon rules](https://dice.saloon.jp/dice/dg_chobo1.html) ·
[Kokugakuin University historical context](https://d-museum.kokugakuin.ac.jp/eos/detail/id=8933)

### Schafkopf v2

Export [pinned v1](https://buildplay.fun/games/0e61b6e3-f79e-4d9e-a6cf-6d6e6a9995d3/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
`presentation.json` from the other presentation fields, and
`translations.json` without synthesized English. Export `game_ui_rules` to
`ui-instructions.txt`, export `game_logic_rules` to `rules.txt`, and take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/ee122e8d/games/declarative/schafkopf.json).
Use sorted two-space UTF-8 JSON and one final LF per file. Apply
[the repair](schafkopf-v1.patch) with `patch -p1 --fuzz=0`. Rebuild the
embedded UI with `python3 tools/build_archived_trick_games.py schafkopf`.

BuildPlay uses opposite-seat partners, fixed heart trumps with Obers and
Unters above them, one 32-card deal, and a draw at 60–60. The repair gives
legal cards direct tap actions, identifies trump cards and the suit to
follow, and shows the last trick winner and the final team scores.
[Schafkopfschule 2024 rules](https://schafkopfschule.de/regeln.html?file=files/inhalte/dokumente/Spielen/Regeln/Schafkopfregeln-Aktuell-2024-04.pdf)
cover the traditional Rufspiel ranking and trick play used by this variant.

### President (Duel) v2

Export [pinned v1](https://buildplay.fun/games/bd0119f6-4e95-47d1-b750-407661bb6b9a/versions/1)
as `ui.js` from `declarative_ui.ui_code`, `presentation.json` from the other
presentation fields, `translations.json` without synthesized English, and
`ui-instructions.txt` from `game_ui_rules`. Use sorted two-space UTF-8 JSON
with one final LF. Apply [the repair](president-duel-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the embedded reducer in the
[authoring package](../declarative/president_duel.json) with
`python3 tools/build_archived_shedding.py president_duel`.

BuildPlay deals 26 cards to each of two players for one hand. The opening play
includes 3♣, 2 is the highest rank, and a pass clears the pile for the last
player to lead again. The first empty hand wins. The repair shows the full hand,
marks legal cards and selected cards, and displays the latest play or pass,
the next action, and the winner.
[Bicycle Presidents](https://bicyclecards.com/how-to-play/presidents) ·
[Pagat President](https://www.pagat.com/climbing/president.html)

For v3, export `ui.js` and `translations.json` from
[pinned v2](https://buildplay.fun/games/bd0119f6-4e95-47d1-b750-407661bb6b9a/versions/2)
using the same formats. Apply [the v2 repair](president-duel-v2.patch) with
`patch -p1 --fuzz=0`. The seats have separate rows and the translated reply
prompts fit the board.

### Brag v2

Export [pinned v1](https://buildplay.fun/games/442a937b-879e-4b40-b91d-c2f122b21dbe/versions/1)
as `server.js` from `server_code`, `ui.js` from `declarative_ui.ui_code`,
and `presentation.json` from the other presentation fields. Export
`translations.json` without synthesized English and `ui-instructions.txt`
from `game_ui_rules`. Take `unit-tests.json` from the
[v1 authoring package](https://github.com/yoav-zibin/course/blob/6e85b6a9/games/declarative/brag.json).
Serialize JSON as sorted two-space UTF-8 with one final LF and preserve the
exported JavaScript line endings. Apply [the repair](brag-v1.patch) with
`patch -p1 --fuzz=0`. Regenerate the embedded reducer with
`python3 tools/build_archived_card_tables.py brag`.

BuildPlay uses one deal for three to six players. Each player chooses Stay or
Fold once. Three 3s are the highest prial, and A-2-3 is the highest run or
running flush. The table confirms the viewer’s own choice during the deal and
shows the compared hands and their ranks after two or more players stay. A lone
stayer wins without revealing. Equal best hands and all-fold deals are draws.
[Pagat Three Card Brag](https://www.pagat.com/vying/brag.html) ·
[Card Games Cafe's table rules](https://cardgamescafe.com/rules/brag-card-game)

### Acquire v2

Export [pinned v1](https://buildplay.fun/games/670ba042-5a03-4459-b594-09fccd4c9804/versions/1)
as `server.js`, `ui.js` from `declarative_ui.ui_code`, and `presentation.json`
from the remaining presentation fields. Export `translations.json` without
synthesized English and `ui-instructions.txt` from `game_ui_rules`. Take
`unit-tests.json` from the [v1 authoring package](https://github.com/yoav-zibin/course/blob/5c8ac557/games/declarative/acquire.json).
Use sorted two-space UTF-8 JSON with one final LF per file. Apply
[the repair](acquire-v1.patch) with `patch -p1 --fuzz=0`. Rebuild the
embedded reducer with `python3 tools/build_archived_economy_games.py acquire`.

BuildPlay deals six tiles to each of two to four players on a 6×6 board with
four hotel chains. The oldest chain survives a size tie, acquired stock is
sold automatically, and the game ends at 11 tiles in a chain or when the bag
runs out. The board marks legal tiles and destinations, prompts for a chain
when founding, displays the share market and holdings, and shows the latest
action and final wealth.
[Renegade Game Studios rulebook](https://renegadegamestudios.com/content/File%20Storage%20for%20site/Rulebooks/Acquire/Acquire_RGS_Rulebook_WEB.pdf)

For v3, export `ui.js` from [pinned v2](https://buildplay.fun/games/670ba042-5a03-4459-b594-09fccd4c9804/versions/2)
and apply [the v2 repair](acquire-v2.patch). Only the legal placement targets
offer a tap action on the board and in the hand.

### Jungle v13

Export `declarative_ui.ui_code` from [Jungle v12](https://buildplay.fun/games/b2fd2252-182a-4946-b61f-e687acb2b825/versions/12) as `ui.js` and apply [the footer repair](jungle-v12-footer.patch). At game end the final move uses the terrain-legend row, leaving the winner and capture details on separate rows.

### Dominion: Seaside v3

Export `server_code` from [Dominion: Seaside v2](https://buildplay.fun/games/e9748f6a-df2a-4ba8-9694-d2ac733bf333/versions/2) as `server.js` and apply [the shuffle repair](dominion-seaside-v2-shuffle.patch). Opening hands and discard reshuffles use the match random stream, so rematches can deal different cards and a given seed still replays the same deal.

### Trivial Pursuit difficulty, Poch sequence play and Jaipur solo description

[Trivial Pursuit v9](https://buildplay.fun/games/ae0fe2d3-95c1-4a52-be83-5b6100cb091f/versions/9) lets the first human to roll choose Easy, Standard or Hard for the match. Each category has five easier and five harder questions. Standard draws from all ten. Computer answer accuracy is 40%, 60% and 85%, respectively. The [difficulty patch](trivial-pursuit-v8-difficulty.patch) applies to v8. Export the server and UI reducers as `server.js` and `ui.js`, the rest of the UI as `declarative_ui.json`, and the unit tests and translations under their field names.

The [Poch rules edit](poch-v2-sequence.patch) clarifies that anyone holding the next card must play it. The [Jaipur description edit](jaipur-v5-solo.patch) identifies the computer opponent in solo play before a match starts. Both edits apply in place to the existing gameplay versions, Poch v2 and Jaipur v5, in all eight languages.

For these patches, serialize JSON as sorted two-space UTF-8 with unescaped Unicode and a final newline. Export plain text fields as UTF-8 with a final newline.

### Catan: Seafarers v7 dice

Export `server_code` from [pinned v6](https://buildplay.fun/games/2b0eb3d7-d297-4aee-86e2-306fd5b29b2b/versions/6)
as `server.js` and apply [the dice repair](catan-seafarers-v6-dice.patch) with
`patch -p1 --fuzz=0`. The match random stream generates each game's roll sequence.

### Catan: Cities & Knights v3 dice

Export `server_code` from [pinned v2](https://buildplay.fun/games/05c3a0f8-45e4-4de4-b150-eec40ddbb5c3/versions/2)
as `server.js` and apply [the dice repair](catan-cities-knights-v2-dice.patch)
with `patch -p1 --fuzz=0`. The match random stream generates each game's roll sequence.

### Catan: Traders & Barbarians v3 dice

Export `server_code` from [pinned v2](https://buildplay.fun/games/ddf64729-967d-43a0-999c-a21a8dec0e2a/versions/2)
as `server.js` and apply [the dice repair](catan-traders-barbarians-v2-dice.patch)
with `patch -p1 --fuzz=0`. The match random stream generates each game's roll sequence.

### Rummy 500 v13 round transition

Export [pinned v12](https://buildplay.fun/games/d340f1d1-31b3-4bde-b5f5-2d10c4a0591d/versions/12)
as `server.js` and export the retained authoring tests as `unit_tests.json`
using sorted two-space UTF-8 JSON with a final LF. Apply
[the round transition repair](rummy-500-v12-next-round.patch) with
`patch -p1 --fuzz=0`. Only the player assigned the next turn can start the round.

### Guandan v11 team outcome

Export [pinned v10](https://buildplay.fun/games/50ebb440-5eda-4cd8-85f2-c171e28f8e88/versions/10)
as `server.js` and export the retained authoring tests as `unit_tests.json`
using sorted two-space UTF-8 JSON with a final LF. Apply
[the team outcome repair](guandan-v10-team-outcome.patch) with
`patch -p1 --fuzz=0`. The match result lists both winning seats independently
of token payouts.

### Monopoly City v15 match randomness

Export `server_code` from [pinned v14](https://buildplay.fun/games/1a94829a-e417-4c3f-b344-c6581412dcb7/versions/14)
as `server.js` and apply [the match randomness repair](monopoly-city-v14-match-randomness.patch)
with `patch -p1 --fuzz=0`. Each new match uses its own random stream for the
opening chance deck and dice seed. The saved state preserves deterministic play.

### Hero Realms v3 match randomness

Export `server_code` from [pinned v2](https://buildplay.fun/games/77966bda-b2cc-443c-acf7-1e2c22a33f88/versions/2)
as `server.js` and apply [the match randomness repair](hero-realms-v2-match-randomness.patch)
with `patch -p1 --fuzz=0`. Each match seeds its starting decks and market from
its own random stream. Discard reshuffles advance the saved seed.

### The Quacks of Quedlinburg v5 match randomness

Export `server_code` from [pinned v4](https://buildplay.fun/games/a37d8e53-5d67-457e-9f6b-3681ff4b6e47/versions/4)
as `server.js` and apply [the bag shuffle repair](the-quacks-of-quedlinburg-v4-match-randomness.patch)
with `patch -p1 --fuzz=0`. The match random stream shuffles each player's
starting bag and reshuffles its chips between rounds.

### Mystic Vale v4 match randomness

Export `server_code` from [pinned v3](https://buildplay.fun/games/bb865e3d-3c48-4fce-8056-e809dbc04a75/versions/3)
as `server.js` and apply [the opening shuffle repair](mystic-vale-v3-match-randomness.patch)
with `patch -p1 --fuzz=0`. The match random stream now shuffles the starting
decks and advancement pool.

### Burgle Bros. v3 match randomness

Export `server_code` from [pinned v2](https://buildplay.fun/games/b293f444-e995-4965-b3c2-edb517ccc388/versions/2)
as `server.js` and apply [the opening shuffle repair](burgle-bros-v2-match-randomness.patch)
with `patch -p1 --fuzz=0`. The match random stream now shuffles the opening
rooms, characters, guard patrols and decks.

### Catan: Explorers & Pirates v3 dice

Export `server_code` from [pinned v2](https://buildplay.fun/games/24bb0fb8-c1f2-488f-ad44-0f25dcabae64/versions/2)
as `server.js` and apply [the dice repair](catan-explorers-pirates-v2-dice.patch)
with `patch -p1 --fuzz=0`. The match random stream generates the 64 dice rolls
at setup. Replaying a match uses the same rolls.

### Natural match outcomes and Scattergories deck shuffle

Export each pinned server source as `server.js` and apply the corresponding patch
with `patch -p1 --fuzz=0`. The outcome patches expose the winner or draw already
computed by the rules. Scattergories uses the match random stream for both
decks and reproduces them with the same seed.

- Sebastopol v10. Export [pinned v9](https://buildplay.fun/games/f06011b5-3444-4a20-af9d-83eac8d9de25/versions/9) and apply [sebastopol-v9-outcome.patch](sebastopol-v9-outcome.patch).
- All Fives v13. Export [pinned v12](https://buildplay.fun/games/c7d6cbeb-e209-4260-a1b5-fcb0cf14ed0e/versions/12) and apply [all-fives-v12-outcome.patch](all-fives-v12-outcome.patch).
- King of New York v10. Export [pinned v9](https://buildplay.fun/games/62abade0-90f9-4e59-9673-9c3db6f60a3f/versions/9) and apply [king-of-new-york-v9-outcome.patch](king-of-new-york-v9-outcome.patch).
- Scattergories v7. Export [pinned v6](https://buildplay.fun/games/ce92cc27-6aa1-4ea3-8432-ce3d9cc89ff9/versions/6) and apply [scattergories-v6-decks.patch](scattergories-v6-decks.patch).
- Shut the Box v16. Export [pinned v15](https://buildplay.fun/games/6f5251ee-c77b-4273-9c96-3768895698ee/versions/15) and apply [shut-the-box-v15-outcome.patch](shut-the-box-v15-outcome.patch).
- Texas 42 v10. Export [pinned v9](https://buildplay.fun/games/7b3a7298-e909-4dde-af22-6a57551ab9b9/versions/9) and apply [texas-42-v9-outcome.patch](texas-42-v9-outcome.patch).
- Quarriors! v11. Export [pinned v10](https://buildplay.fun/games/466f4538-0022-4296-b006-b4a1002b559a/versions/10) and apply [quarriors-v10-outcome.patch](quarriors-v10-outcome.patch).
- Ingenious v10. Export [pinned v9](https://buildplay.fun/games/fd0d9e26-e912-4777-a13d-d03a30f7ab24/versions/9) and apply [ingenious-v9-outcome.patch](ingenious-v9-outcome.patch).

### Star Wars: Destiny v11

Export [pinned v10](https://buildplay.fun/games/035dea3e-2234-4b3d-b689-87d253075573/versions/10)
as `server.js` and apply [the outcome repair](star-wars-destiny-v10-outcome.patch)
with `patch -p1 --fuzz=0`. Natural finishes send the existing winner or draw
to the Portal.

### Roll for the Galaxy v10

Export [pinned v9](https://buildplay.fun/games/9811c396-3166-4945-9754-a6bc7749354d/versions/9)
as `server.js` and apply [the outcome repair](roll-for-the-galaxy-v9-outcome.patch)
with `patch -p1 --fuzz=0`. Natural finishes send the existing winner or draw
to the Portal.

### Farkle v12

Export [pinned v11](https://buildplay.fun/games/7ef98cb4-dc49-462e-8141-42d725910de4/versions/11)
as `server.js` and apply [the outcome repair](farkle-v11-outcome.patch)
with `patch -p1 --fuzz=0`. Natural finishes send the existing winner or draw
to the Portal.

### Sittuyin v15

Export [pinned v14](https://buildplay.fun/games/05029c9d-c266-426e-b96c-b6dac311d90c/versions/14)
as `server.js` and apply [the outcome repair](sittuyin-v14-outcome.patch)
with `patch -p1 --fuzz=0`. Natural finishes send the existing winner or draw
to the Portal.

### Riichi Mahjong v15

Export [pinned v14](https://buildplay.fun/games/e370e114-3822-4aa3-b760-f84b89f651f5/versions/14)
as `server.js` and apply [the outcome repair](riichi-mahjong-v14-outcome.patch)
with `patch -p1 --fuzz=0`. At a natural finish, the Portal receives the
top-scoring seat or a draw on tied top scores, including in free matches.

### Hong Kong Mahjong v16

Export [pinned v15](https://buildplay.fun/games/db333716-cdc9-442f-aa4d-6e2f3899ffbd/versions/15)
as `server.js` and apply [the outcome repair](hong-kong-mahjong-v15-outcome.patch)
with `patch -p1 --fuzz=0`. The Portal receives the top-scoring seat or a draw
whether the fourth hand ends in a win or a draw.


### Trivial Pursuit Hard question pools

[Trivial Pursuit v11](https://buildplay.fun/games/ae0fe2d3-95c1-4a52-be83-5b6100cb091f/versions/11) adds 48 original questions to the Hard pools. Each category draws its existing questions first so seeded opening examples retain their selections. It then draws unseen additions before recycling the pool. The patch changes only the server rules and leaves difficulty, scoring and the presentation on their existing contracts.

Apply [the Hard question pool patch](trivial-pursuit-v10-hard-questions.patch) to the published v10 `server.js`. The game-content PATCH passed server verification. Reference facts include the [Academy Awards database](https://www.oscars.org/oscars), [IOC Winter Games history](https://www.olympics.com/ioc/olympic-legacy/100-years-winter-legacy), [NIST SI unit definitions](https://www.nist.gov/pml/special-publication-330/sp-330-section-2) and [National Gallery painting catalogue](https://www.nationalgallery.org.uk/painting-items/jan-van-eyck-the-arnolfini-portrait).

### Multi-hand Spades and Hearts

For Spades v5 and Hearts v9, export the corresponding published import package.
Save the server and UI code as `server.js` and `ui.js`. Save the UI string
table as `strings.json`. Export the other fields named in each patch as
sorted, two-space-indented UTF-8 JSON, with one trailing newline. Export the
description, rules and UI instructions as plain text in the named `.txt` files.

- [Spades partnership scoring](spades-v5-multi-hand.patch) adds bidding, nil,
  team contracts, bags, legal leads and cumulative scoring to 500.
- [Hearts passing and cumulative scoring](hearts-v9-multi-hand.patch) adds
  left, right, across and hold hands, scoring to 100, and a separate position
  for the final objective beneath the score labels.
