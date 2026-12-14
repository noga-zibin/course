"use strict";
// Carioca (declarative edition). The rules below, between the shared markers,
// are the reference server (sample-games/carioca/server.js) unchanged; the
// builder copies them into the presentation too (the Suggest button uses the
// sample's own findContract). The game object is the sample's, plus a
// player-count check, an unknown-player check and the match outcome.
// ---- shared rules

// Carioca: the Argentine and Chilean contract rummy, for 2 to 5 players.
// Rules: www.pagat.com/rummy/carioca.html (John McLeod), "Loba / Carioca": Carioca follows Central American
// Loba with seven rounds, Carioca's card values and Carioca's joker rule. en.wikipedia.org/wiki/Carioca_(card_game)
// is incomplete (the sheet's link), so the pagat page is the source.
// Two 52-card decks and 4 jokers (108 cards). Seven rounds; each deals 11 cards (12 in round 7) and turns the next
// card up to start the discard pile. A turn: draw the top card of the stock or of the discard pile; optionally put
// cards down; discard one card. To put down anything a player first lays down the round's contract, exactly:
//   1: two trios  2: one escalera and one trio  3: two escaleras  4: three trios  5: two trios and one escalera
//   6: two escaleras and one trio  7: three escaleras.
// A trio is three cards of one rank (any suits); an escalera is four cards of one suit in sequence (ace high or low,
// never both, so K-A-2-3 is not one). In the contract each trio or escalera holds at most one joker. On later turns
// (not the turn of the contract) the player may add any number of cards to any trio or escalera on the table, their
// own or another player's, including jokers, but may not start new ones; an escalera grows at either end, and a
// joker anywhere in an escalera may be replaced by the card it stands for, the joker moving to an end. The first
// player to get rid of all their cards ends the round; everyone else scores the cards left in hand: joker 50,
// ace 20, J Q K 10, other cards their face value. After seven rounds the lowest total wins.
// Choices where the page is silent: the turn order goes up the seats and the first player moves one seat each round;
// a player always ends a turn by discarding, so they keep at least one card while putting cards down; when the stock
// runs out, the discard pile except its top card is shuffled into a new stock (if there is still nothing to draw,
// the round ends with everyone scoring their hand); when cards are put down the game arranges each escalera, putting
// a joker in the gap it fills or, if there is none, at the high end (the low end if the high end is an ace); a
// replaced joker moves to the high end if it fits there, otherwise the low end; ties for the lowest total share the win.

const SUITS = "SHDC", RANKS = "A23456789TJQK", JOKER = "XX";
const CONTRACTS = [[2, 0], [1, 1], [0, 2], [3, 0], [2, 1], [1, 2], [0, 3]]; // [trios, escaleras]
const ROUNDS = CONTRACTS.length;
const dealSize = (round) => (round === ROUNDS - 1 ? 12 : 11);

const isJoker = (c) => c === JOKER;
const rankOf = (c) => RANKS.indexOf(c[0]) + 1;        // ace 1 ... king 13
const suitOf = (c) => c[1];
function cardPoints(c) {
  if (isJoker(c)) return 50;
  const r = rankOf(c);
  return r === 1 ? 20 : r >= 10 ? 10 : r;
}
const handPoints = (hand) => hand.reduce((s, c) => s + cardPoints(c), 0);

function newDeck() {
  const deck = [];
  for (let d = 0; d < 2; d++) for (const s of SUITS) for (const r of RANKS) deck.push(r + s);
  for (let j = 0; j < 4; j++) deck.push(JOKER);
  return deck;
}

function shuffle(list, rng) {
  const a = list.slice();
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rng() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}

/** Removes [cards] from [hand]; null if the hand lacks one. */
function takeCards(hand, cards) {
  const left = hand.slice();
  for (const c of cards) {
    const k = left.indexOf(c);
    if (k < 0) return null;
    left.splice(k, 1);
  }
  return left;
}

// ---- Trios and escaleras.

/** A trio of exactly three cards with at most one joker, or null. */
function asTrio(cards) {
  if (cards.length !== 3) return null;
  const naturals = cards.filter((c) => !isJoker(c));
  if (naturals.length < 2 || naturals.some((c) => c[0] !== naturals[0][0])) return null;
  return { kind: "trio", rank: naturals[0][0], cards: cards.slice() };
}

/** Position of a natural card in an escalera: ace counts 1 or 14. */
function positions(c) { const r = rankOf(c); return r === 1 ? [1, 14] : [r]; }

/** An escalera of exactly four cards with at most one joker, arranged low to high, or null. */
function asEscalera(cards) {
  if (cards.length !== 4) return null;
  const naturals = cards.filter((c) => !isJoker(c));
  const jokers = cards.length - naturals.length;
  if (jokers > 1 || naturals.some((c) => suitOf(c) !== suitOf(naturals[0]))) return null;
  for (const aceHigh of [false, true]) {
    const vals = naturals.map((c) => (rankOf(c) === 1 ? (aceHigh ? 14 : 1) : rankOf(c)));
    if (new Set(vals).size !== vals.length) continue;
    const lo = Math.min(...vals), hi = Math.max(...vals);
    if (hi - lo + 1 > 4) continue;
    let low = lo;
    if (hi - lo + 1 < 4) low = hi + (4 - (hi - lo + 1)) <= 14 ? lo : lo - (4 - (hi - lo + 1));
    if (low < 1 || low + 3 > 14) continue;
    const row = [];
    for (let p = low; p < low + 4; p++) { const k = vals.indexOf(p); row.push(k >= 0 ? naturals[k] : JOKER); }
    return { kind: "esc", suit: suitOf(naturals[0]), low, cards: row };
  }
  return null;
}

/** [meld] with [cards] added, or null. Escaleras take naturals at either end; jokers go high, else low. */
function extend(meld, cards) {
  if (meld.kind === "trio") {
    if (cards.some((c) => !isJoker(c) && c[0] !== meld.rank)) return null;
    return { ...meld, cards: meld.cards.concat(cards) };
  }
  let low = meld.low, row = meld.cards.slice();
  const naturals = cards.filter((c) => !isJoker(c));
  let jokers = cards.length - naturals.length;
  let left = naturals.slice();
  while (left.length) {
    const high = low + row.length - 1;
    const k = left.findIndex((c) => suitOf(c) === meld.suit && (positions(c).includes(low - 1) || positions(c).includes(high + 1)));
    if (k < 0) return null;
    const c = left.splice(k, 1)[0];
    if (positions(c).includes(high + 1)) row.push(c); else { row.unshift(c); low--; }
  }
  while (jokers-- > 0) {
    const high = low + row.length - 1;
    if (high < 14) row.push(JOKER); else if (low > 1) { row.unshift(JOKER); low--; } else return null;
  }
  return { ...meld, low, cards: row };
}

/** [meld] with the joker that [card] stands for replaced by it, the joker moved to an end; or null. */
function replaceJoker(meld, card) {
  if (meld.kind !== "esc" || isJoker(card) || suitOf(card) !== meld.suit) return null;
  const k = meld.cards.findIndex((c, i) => isJoker(c) && positions(card).includes(meld.low + i));
  if (k < 0) return null;
  const row = meld.cards.slice();
  row[k] = card;
  const high = meld.low + row.length - 1;
  if (high < 14) return { ...meld, cards: row.concat([JOKER]) };
  if (meld.low > 1) return { ...meld, low: meld.low - 1, cards: [JOKER].concat(row) };
  return null;
}

// ---- Rounds and turns.

function deal(state, round, rng) {
  const n = state.hands.length;
  const deck = shuffle(newDeck(), rng);
  const size = dealSize(round);
  const hands = [];
  for (let i = 0; i < n; i++) hands.push(deck.slice(i * size, (i + 1) * size));
  const discard = [deck[n * size]];
  const stock = deck.slice(n * size + 1);
  const first = round % n;
  return { ...state, round, hands, stock, discard, melds: [], down: Array(n).fill(false), just_down: false, taken: null,
           to_move: first, phase: "draw" };
}

function endRound(state, outSeat, rng) {
  const scores = state.hands.map((h, i) => (i === outSeat ? 0 : handPoints(h)));
  const totals = state.totals.map((t, i) => t + scores[i]);
  const history = state.history.concat([{ round: state.round, out: outSeat, scores, hands: state.hands }]);
  const next = { ...state, totals, history };
  if (state.round + 1 >= ROUNDS) {
    const best = Math.min(...totals);
    return { ...next, phase: "over", over: true, winners: totals.map((t, i) => i).filter((i) => totals[i] === best) };
  }
  return deal(next, state.round + 1, rng);
}

function apply(state, seat, move, rng) {
  if (state.over) throw new InvalidMove("the game is over");
  if (seat !== state.to_move) throw new InvalidMove("it is not your turn");
  const hand = state.hands[seat];
  const setHand = (h) => state.hands.map((x, i) => (i === seat ? h : x));
  if (move.draw !== undefined) {
    if (state.phase !== "draw") throw new InvalidMove("you have already drawn");
    if (move.draw === "discard") {
      if (!state.discard.length) throw new InvalidMove("the discard pile is empty");
      const card = state.discard[state.discard.length - 1];
      return { ...state, hands: setHand(hand.concat([card])), discard: state.discard.slice(0, -1), phase: "play", taken: card,
               last: { seat, kind: "take", card } };
    }
    let stock = state.stock, discard = state.discard;
    if (!stock.length) {
      stock = shuffle(discard.slice(0, -1), rng);
      discard = discard.slice(-1);
      if (!stock.length) return endRound({ ...state, last: { seat, kind: "stuck" } }, null, rng);
    }
    return { ...state, hands: setHand(hand.concat([stock[0]])), stock: stock.slice(1), discard, phase: "play", taken: null,
             last: { seat, kind: "draw" } };
  }
  if (state.phase !== "play") throw new InvalidMove("draw a card first");
  if (move.discard !== undefined) {
    const left = takeCards(hand, [move.discard]);
    if (left === null) throw new InvalidMove("you do not have that card");
    const n = state.hands.length;
    const next = { ...state, hands: setHand(left), discard: state.discard.concat([move.discard]),
                   last: { seat, kind: "discard", card: move.discard } };
    if (!left.length) return endRound(next, seat, rng);
    return { ...next, to_move: (seat + 1) % n, phase: "draw", just_down: false };
  }
  if (move.meld !== undefined) {
    if (state.down[seat]) throw new InvalidMove("you have already put down your contract");
    const [trios, escs] = CONTRACTS[state.round];
    const melds = move.meld.map((cards) => asTrio(cards) || asEscalera(cards));
    if (melds.some((m) => m === null)) throw new InvalidMove("each group must be a trio or an escalera");
    if (melds.filter((m) => m.kind === "trio").length !== trios || melds.filter((m) => m.kind === "esc").length !== escs) {
      throw new InvalidMove("put down exactly this round's contract");
    }
    const left = takeCards(hand, move.meld.flat());
    if (left === null) throw new InvalidMove("you do not have those cards");
    if (!left.length) throw new InvalidMove("keep a card to discard");
    const placed = melds.map((m) => ({ ...m, owner: seat }));
    return { ...state, hands: setHand(left), melds: state.melds.concat(placed), down: state.down.map((d, i) => d || i === seat),
             just_down: true, last: { seat, kind: "meld" } };
  }
  // Adding to a trio or escalera, or replacing a joker.
  if (!state.down[seat]) throw new InvalidMove("put down your contract first");
  if (state.just_down) throw new InvalidMove("add cards on a later turn");
  const spec = move.add || move.replace;
  if (!(spec.meld >= 0 && spec.meld < state.melds.length)) throw new InvalidMove("choose a trio or escalera on the table");
  const cards = move.add ? spec.cards : [spec.card];
  const left = takeCards(hand, cards);
  if (left === null) throw new InvalidMove("you do not have those cards");
  if (!left.length) throw new InvalidMove("keep a card to discard");
  const target = state.melds[spec.meld];
  const changed = move.add ? extend(target, cards) : replaceJoker(target, spec.card);
  if (!changed) throw new InvalidMove("those cards do not fit there");
  return { ...state, hands: setHand(left), melds: state.melds.map((m, i) => (i === spec.meld ? changed : m)),
           last: { seat, kind: move.add ? "add" : "replace", meld: spec.meld } };
}

const CARD = /^([A23456789TJQK][SHDC]|XX)$/;
function validateMove(move) {
  const card = (c) => typeof c === "string" && CARD.test(c);
  const ok = move && typeof move === "object" && !Array.isArray(move) && Object.keys(move).length === 1 && (
    move.draw === "stock" || move.draw === "discard" || card(move.discard) ||
    (Array.isArray(move.meld) && move.meld.length >= 1 && move.meld.length <= 3 &&
      move.meld.every((g) => Array.isArray(g) && g.length >= 1 && g.length <= 4 && g.every(card))) ||
    (move.add && typeof move.add === "object" && Object.keys(move.add).length === 2 && Number.isInteger(move.add.meld) &&
      Array.isArray(move.add.cards) && move.add.cards.length >= 1 && move.add.cards.length <= 12 && move.add.cards.every(card)) ||
    (move.replace && typeof move.replace === "object" && Object.keys(move.replace).length === 2 && Number.isInteger(move.replace.meld) &&
      card(move.replace.card)));
  if (!ok) throw new InvalidMove("send one draw, put-down, addition or discard");
}

const seatOf = (ctx, playerId) => ctx.players.findIndex((p) => p.id === playerId);

function payouts(winners, ctx) {
  const humans = ctx.players.filter((p) => p.kind === "human");
  if (!humans.length) return {};
  const out = Object.fromEntries(humans.map((h) => [h.id, 0]));
  const takers = winners.map((i) => ctx.players[i]).filter((p) => p.kind === "human");
  const pool = takers.length ? takers : humans;
  const share = Math.floor(ctx.pot / pool.length);
  pool.forEach((p, i) => { out[p.id] = share + (i < ctx.pot - share * pool.length ? 1 : 0); });
  return out;
}

// ---- The computer.

/** Every way to lay the contract [trios, escs] from [hand] keeping at least one card; returns the first found. */
function findContract(hand, round) {
  const [trios, escs] = CONTRACTS[round];
  const count = {};
  for (const c of hand) count[c] = (count[c] || 0) + 1;
  const jokers = count[JOKER] || 0;
  const options = [];
  const seen = new Set();
  const offer = (kind, cards) => { const key = kind + cards.slice().sort().join(); if (!seen.has(key)) { seen.add(key); options.push({ kind, cards }); } };
  for (const r of RANKS) {
    const all = hand.filter((c) => c[0] === r);
    for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) {
      for (let k = j + 1; k < all.length; k++) offer("trio", [all[i], all[j], all[k]]);
      if (jokers) offer("trio", [all[i], all[j], JOKER]);
    }
  }
  for (const s of SUITS) {
    for (let low = 1; low <= 11; low++) {
      const row = [];
      let missing = 0;
      for (let p = low; p < low + 4; p++) {
        const r = RANKS[(p - 1) % 13] + s;
        if (count[r]) row.push(r); else { missing++; row.push(JOKER); }
      }
      if (missing === 0) offer("esc", row);
      if (missing <= 1 && jokers) {
        // A joker can stand in any one position, even for a card the hand holds.
        for (let k = 0; k < 4; k++) if (missing === 0 || row[k] === JOKER) offer("esc", row.map((c, i) => (i === k ? JOKER : c)));
      }
    }
  }
  const want = Array(trios).fill("trio").concat(Array(escs).fill("esc"));
  const chosen = [];
  function search(k, left, from) {
    if (k === want.length) return left.length >= 1;
    for (let i = (k > 0 && want[k] === want[k - 1] ? from : 0); i < options.length; i++) {
      if (options[i].kind !== want[k]) continue;
      const rest = takeCards(left, options[i].cards);
      if (rest === null) continue;
      chosen.push(options[i].cards);
      if (search(k + 1, rest, i + 1)) return true;
      chosen.pop();
    }
    return false;
  }
  return search(0, hand, 0) ? chosen.slice() : null;
}

/** A card from [hand] that fits some meld (keeping one card to discard), as an add move, or null. */
function findAdd(state, hand) {
  if (hand.length < 2) return null;
  // Natural cards first; a joker only when nothing else fits.
  for (const c of hand.filter((d) => !isJoker(d)).concat(hand.filter(isJoker))) {
    for (let m = 0; m < state.melds.length; m++) if (extend(state.melds[m], [c])) return { add: { meld: m, cards: [c] } };
  }
  return null;
}

/** How much [c] helps [hand] toward this round's contract: jokers most, then pairs (if trios are needed) and
 *  near sequences of one suit (if escaleras are needed). */
function usefulness(hand, c, round) {
  if (isJoker(c)) return 100;
  const [trios, escs] = CONTRACTS[round];
  let u = 0, skipped = false;
  const sameRank = hand.filter((d) => d[0] === c[0]).length;
  if (trios && sameRank >= 2 && sameRank <= 3) u += 3 * (sameRank - 1);
  for (const d of hand) {
    if (d === c && !skipped) { skipped = true; continue; }
    if (isJoker(d) || d === c) continue;
    if (escs && suitOf(d) === suitOf(c)) {
      const gap = Math.min(...positions(d).flatMap((a) => positions(c).map((b) => Math.abs(a - b))));
      if (gap === 1) u += 2; else if (gap === 2 || gap === 3) u += 1;
    }
  }
  return u;
}

function computerAction(state, seat, rng) {
  const hand = state.hands[seat];
  if (state.phase === "draw") {
    const top = state.discard[state.discard.length - 1];
    const worst = Math.min(...hand.map((c) => usefulness(hand, c, state.round)));
    const helps = !top ? false : state.down[seat] ? state.melds.some((m) => extend(m, [top]))
      : isJoker(top) || usefulness(hand.concat([top]), top, state.round) > Math.max(worst, 1);
    if (top && helps) {
      return { draw: "discard" };
    }
    return { draw: "stock" };
  }
  if (!state.down[seat]) {
    const contract = findContract(hand, state.round);
    if (contract) return { meld: contract };
  } else if (!state.just_down) {
    const add = findAdd(state, hand);
    if (add) return add;
  }
  // Discard the least useful card, the highest-scoring among equals; now and then any other card, so two
  // computers waiting on each other's cards don't wait forever.
  const spare = hand.filter((c) => !isJoker(c) && c !== state.taken);
  if (spare.length && rng() < 0.2) return { discard: spare[Math.floor(rng() * spare.length)] };
  let worst = null, worstScore = Infinity;
  for (const c of hand) {
    if (c === state.taken && hand.length > 1 && hand.some((d) => d !== c)) continue; // don't hand the card straight back
    const s = usefulness(hand, c, state.round) * 100 - cardPoints(c) + rng() * 0.5;
    if (s < worstScore) { worstScore = s; worst = c; }
  }
  return { discard: worst };
}
// ---- end shared rules ----

const game = {
  newMatch(ctx) {
    const n = ctx.players.length;
    if (n < 2 || n > 5) throw new InvalidMove("two to five players");
    const base = { round: 0, hands: Array.from({ length: n }, () => []), stock: [], discard: [], melds: [], down: [],
                   just_down: false, taken: null, to_move: 0, phase: "draw", totals: Array(n).fill(0), history: [], last: null,
                   over: false, winners: null };
    const state = deal(base, 0, () => ctx.random());
    return { state, turn: [ctx.players[state.to_move].id] };
  },

  applyMove(state, playerId, move, ctx) {
    validateMove(move);
    if (seatOf(ctx, playerId) < 0) throw new InvalidMove("unknown player");
    const next = apply(state, seatOf(ctx, playerId), move, () => ctx.random());
    if (next.over) {
      // The lowest totals share the win.
      return { state: next, turn: null, payouts: payouts(next.winners, ctx),
               outcome: { kind: "win", winner_ids: next.winners.map((s) => ctx.players[s].id) } };
    }
    return { state: next, turn: [ctx.players[next.to_move].id] };
  },

  // The computer puts its contract down as soon as it can, then adds cards to the table and discards its
  // least useful card.
  computerMove(state, playerId, ctx) {
    return computerAction(state, seatOf(ctx, playerId), () => ctx.random());
  },

  randomMove(state, playerId, ctx) {
    const seat = seatOf(ctx, playerId);
    const hand = state.hands[seat];
    if (ctx.random() < 0.9) return computerAction(state, seat, () => ctx.random());
    if (state.phase === "draw") return { draw: state.discard.length ? "discard" : "stock" };
    return { discard: hand[Math.floor(ctx.random() * hand.length)] };
  },

  viewFor(state, playerId, ctx) {
    const seat = playerId === null ? -1 : seatOf(ctx, playerId);
    return {
      round: state.round, rounds: ROUNDS, contract: CONTRACTS[state.round], to_move: state.to_move, phase: state.phase,
      my_hand: seat >= 0 ? state.hands[seat] : null, hand_counts: state.hands.map((h) => h.length),
      stock_count: state.stock.length, discard_top: state.discard.length ? state.discard[state.discard.length - 1] : null,
      melds: state.melds, down: state.down, just_down: state.just_down, totals: state.totals, history: state.history,
      last: state.last, over: state.over, winners: state.winners, my_seat: seat >= 0 ? seat : null,
    };
  },
};
