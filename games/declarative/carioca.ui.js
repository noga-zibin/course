// Carioca presentation. Pure JSON in, JSON scene out. The shared rules (from
// the reference server) are prepended by the builder.
//
// Layout (600 x 1060): status, hint, the round's contract and everyone's
// totals; the table (the other players, stock, discard, and every trio and
// escalera put down, in the colour of its owner); your hand and the buttons.
// A turn: tap the stock or the discard to draw. Before your contract is down,
// select cards and "Make group" for each trio or escalera, then "Put down"
// (💡 Suggest makes the groups the computer would). Afterwards, select cards and
// tap a trio or escalera on the table to add them (one card can also swap for
// a joker it stands for). To end the turn, select one card and "Discard".
var SEAT_HEX = ['#FF5FA2', '#FFD84D', '#5FD4FF', '#C6F432', '#B49BFF'];
var SEAT_KEYS = ['rose', 'gold', 'sky', 'lime', 'violet'];
var SUIT_SYMBOL = {S: '♠', H: '♥', D: '♦', C: '♣'};
var HAND_Y = 600;

function fill(text, values) {
  return String(text).replace(/\{(\w+)\}/g, function (match, key) { return values[key] === undefined ? match : String(values[key]); });
}

var gameUI = {
  reduce: function (message, local) {
    var m = message.type === 'ui_event' ? message.state_changed : message;
    var S = Object.assign({}, SOURCE_STRINGS, m.strings || {});
    var view = m.view, event = message.type === 'ui_event' ? message.event : null;
    var players = m.players || [], n = view.hand_counts.length;
    var me = view.my_seat === null ? 0 : view.my_seat;
    var colorName = function (seat) { return S['color_' + SEAT_KEYS[seat]]; };
    var plainName = function (seat) { var p = players[seat]; return p && p.name ? p.name : fill(S.player, {n: seat + 1}); };
    var name = function (seat) {
      var label = fill(S.seat_name, {color: colorName(seat), name: plainName(seat)});
      return seat === m.my_player_index ? fill(S.you, {name: label}) : label;
    };
    var short = function (c) { return isJoker(c) ? '★' : (c[0] === 'T' ? '10' : c[0]) + SUIT_SYMBOL[c[1]]; };
    var cardName = function (c) { return isJoker(c) ? S.joker : fill(S.card_label, {rank: c[0] === 'T' ? '10' : c[0], suit: S['suit_' + c[1]]}); };
    var cardType = function (c, size) { return size + (isJoker(c) ? '_joker' : c[1] === 'D' || c[1] === 'H' ? '_red' : '_black'); };
    var over = m.status === 'over' || view.over;
    var seat = view.to_move;
    var acting = !over && m.status === 'ongoing' && !m.replay && m.acting_for_player_index === seat && view.my_seat === seat;
    var hand = view.my_hand || [];
    var key = view.round + ':' + seat + ':' + view.phase + ':' + hand.join('') + ':' + view.melds.length + ':' + JSON.stringify(view.last);
    if (!local || local.key !== key) local = {key: key, sel: [], groups: [], used: [], note: null};
    var playing = acting && view.phase === 'play';
    var down = view.down[me];
    var suggestion = playing && !down ? findContract(hand, view.round) : null;
    var selCards = function () { return local.sel.map(function (i) { return hand[i]; }); };
    var result = {};
    if (event && acting && (event.type === 'tap' || event.type === 'drop')) {
      var id = event.type === 'drop' ? event.target_id : event.id, match;
      var patch = function (p) { local = Object.assign({}, local, p); };
      if (id === 'draw_stock' && view.phase === 'draw') result.make_move = {draw: 'stock'};
      else if (id === 'draw_discard' && view.phase === 'draw' && view.discard_top) result.make_move = {draw: 'discard'};
      else if (playing && (match = /^pick-(\d+)-/.exec(id))) {
        var i = Number(match[1]);
        if (i < hand.length && local.used.indexOf(i) < 0) {
          patch({sel: local.sel.indexOf(i) >= 0 ? local.sel.filter(function (x) { return x !== i; }) : local.sel.concat([i]), note: null});
        }
      } else if (playing && !down && id === 'make_group') {
        var cards = selCards();
        if (asTrio(cards) || asEscalera(cards)) patch({groups: local.groups.concat([cards]), used: local.used.concat(local.sel), sel: [], note: null});
        else patch({note: S.not_a_group});
      } else if (playing && !down && /^suggest/.test(id) && suggestion) {
        var used = [];
        suggestion.forEach(function (g) { g.forEach(function (c) { for (var k = 0; k < hand.length; k++) if (hand[k] === c && used.indexOf(k) < 0) { used.push(k); return; } }); });
        patch({groups: JSON.parse(JSON.stringify(suggestion)), used: used, sel: [], note: null});
      } else if (playing && !down && id === 'clear_groups') patch({groups: [], used: [], sel: [], note: null});
      else if (playing && !down && id === 'put_down' && local.groups.length) result.make_move = {meld: local.groups};
      else if (playing && down && !view.just_down && (match = /^meld-(\d+)$/.exec(id))) {
        var mi = Number(match[1]), add = selCards(), target = view.melds[mi];
        if (target && add.length && add.length < hand.length && extend(target, add)) result.make_move = {add: {meld: mi, cards: add}};
        else if (target && add.length === 1 && hand.length > 1 && replaceJoker(target, add[0])) result.make_move = {replace: {meld: mi, card: add[0]}};
        else patch({note: S.does_not_fit});
      } else if (playing && id === 'discard' && local.sel.length === 1 && !local.groups.length) result.make_move = {discard: hand[local.sel[0]]};
    }

    var pieces = [], targets = [], labels = [];
    // ---- the other players ----
    var others = [];
    for (var s = 0; s < n; s++) if (s !== me || view.my_seat === null) others.push(s);
    others.forEach(function (s, k) {
      var text = (s === seat && !over ? '▸ ' : '') + plainName(s) + ' · ' + view.hand_counts[s] + (view.down[s] ? ' · ✓' : '');
      labels.push({id: 'seat-' + s, text: text, x: 14 + (k % 3) * 196, y: 104 + Math.floor(k / 3) * 18, font_size: 13, color: SEAT_HEX[s]});
    });
    // ---- stock and discard ----
    pieces.push({id: 'stock', type: 'back', board: 'table', position: {x: 60, y: 90}, text: String(view.stock_count), z: 1, actions: [], aria_label: fill(S.stock, {count: view.stock_count})});
    if (view.discard_top) pieces.push({id: 'discard-top', type: cardType(view.discard_top, 'mid'), board: 'table', position: {x: 160, y: 90}, text: short(view.discard_top), z: 1,
                                       actions: [], aria_label: S.discard_pile + ': ' + cardName(view.discard_top)});
    if (acting && view.phase === 'draw') {
      targets.push({id: 'draw_stock', board: 'table', position: {x: 60, y: 90}, asset: 'ring_mid', hit_area: {x: -32, y: -44, width: 64, height: 88}, aria_label: S.draw_stock});
      if (view.discard_top) targets.push({id: 'draw_discard', board: 'table', position: {x: 160, y: 90}, asset: 'ring_mid', hit_area: {x: -32, y: -44, width: 64, height: 88}, aria_label: S.take_discard});
    }
    var lastText = view.last ? S['last_' + view.last.kind] : null;
    if (lastText) labels.push({id: 'last', text: fill(lastText, {name: name(view.last.seat)}), x: 210, y: 100 + 80, font_size: 13, color: '#9AA3B8'});
    // ---- trios and escaleras on the table ----
    labels.push({id: 'table-title', text: view.melds.length ? S.table : S.table_empty, x: 14, y: 100 + 146, font_size: 13, color: '#9AA3B8'});
    var rows = Math.max(1, Math.ceil(view.melds.length / 2)), rowH = Math.min(64, 320 / rows), k2 = rowH / 64;
    view.melds.forEach(function (meld, i) {
      var col = i % 2, row = Math.floor(i / 2), x0 = 12 + col * 296, y = 176 + row * rowH + rowH / 2;
      var step = Math.min(24 * k2 + 4, (240 - 40 * k2) / Math.max(1, meld.cards.length - 1));
      pieces.push({id: 'owner-' + i, type: 'owner' + meld.owner, board: 'table', position: {x: x0 + 6, y: y}, scale: k2, z: 1, actions: [], aria_label: fill(S.owner, {name: name(meld.owner)})});
      meld.cards.forEach(function (c, j) {
        pieces.push({id: 'm-' + i + '-' + j, type: cardType(c, 'mini'), board: 'table', position: {x: x0 + 34 * k2 + j * step, y: y}, scale: k2, z: 2 + j,
                     text: short(c), actions: [], aria_label: cardName(c)});
      });
      if (playing && down && !view.just_down && local.sel.length) {
        targets.push({id: 'meld-' + i, board: 'table', position: {x: x0 + 140, y: y}, asset: 'ring_meld', hit_area: {x: -142, y: -rowH / 2 + 2, width: 284, height: rowH - 4},
                      aria_label: fill(S.add_here, {n: i + 1, name: name(meld.owner)})});
      }
    });
    if (local.groups.length) {
      labels.push({id: 'staged', text: S.staged + ' ' + local.groups.map(function (g) { return g.map(short).join(' '); }).join(' · '), x: 14, y: HAND_Y - 22, font_size: 13, color: '#C6F432'});
    }

    // ---- your hand ----
    if (view.my_seat !== null) {
      labels.push({id: 'hand-title', text: S.your_hand + ' · ' + hand.length, x: 14, y: HAND_Y + 4, font_size: 13, color: '#9AA3B8'});
      var cols = Math.max(9, Math.ceil(hand.length / 4)), spacing = 576 / cols;
      hand.forEach(function (c, i) {
        var row = Math.floor(i / cols), col = i % cols, chosen = local.sel.indexOf(i) >= 0, used = local.used.indexOf(i) >= 0;
        var pos = {x: 12 + spacing / 2 + col * spacing, y: 76 + row * 96 - (chosen ? 14 : 0)};
        pieces.push({id: 'h-' + i, type: cardType(c, 'card'), board: 'hand', position: pos, z: 2 + i, text: short(c), opacity: used ? 0.3 : 1, actions: [], aria_label: cardName(c)});
        if (playing && !used) targets.push({id: 'pick-' + i + '-' + c, board: 'hand', position: pos, asset: chosen ? 'ring_on' : 'ring',
                                            hit_area: {x: -spacing / 2, y: -44, width: spacing, height: 88}, aria_label: fill(chosen ? S.unselect_card : S.select_card, {card: cardName(c)})});
      });
    }
    if (playing) {
      var btn = function (tid, x, w, color, label, aria) {
        targets.push({id: tid, board: 'hand', position: {x: x, y: 424}, color: color, label: label, hit_area: {x: -w / 2, y: -24, width: w, height: 48}, aria_label: aria});
      };
      if (!down) {
        if (suggestion && !local.groups.length) {
          var sid = 'suggest';
          suggestion.forEach(function (g) { g.forEach(function (c) { if (sid.length < 76) sid += '_' + c; }); });
          btn(sid, 62, 112, '#ffe08a', S.suggest_btn, S.suggest_label);
        }
        if (local.sel.length >= 3) btn('make_group', 182, 112, '#d8deea', S.make_group, S.make_group);
        if (local.groups.length) {
          btn('put_down', 302, 112, '#b9f5a6', S.put_down, S.put_down);
          btn('clear_groups', 422, 112, '#e3e6ee', S.clear_groups, S.clear_groups);
        }
      }
      if (local.sel.length === 1 && !local.groups.length) btn('discard', 530, 120, '#ffd2a6', S.discard, fill(S.discard_card, {card: cardName(hand[local.sel[0]])}));
    }

    // ---- status, hint, contract, totals ----
    var status, hint = '';
    if (over) {
      var ws = view.winners || [];
      status = ws.length > 1 ? S.shared_win : ws[0] === m.my_player_index ? S.you_win : fill(S.player_wins, {name: name(ws[0])});
    } else if (acting && view.phase === 'draw') status = S.draw_turn;
    else if (acting) {
      status = S.play_turn;
      hint = local.note || (!down ? S.play_hint_up : view.just_down ? S.play_hint_just : S.play_hint_down);
    } else status = view.my_seat === null ? S.watching : fill(S.waiting, {name: name(seat)});
    if (!acting && !over && view.history.length && view.melds.length === 0 && view.down.every(function (d) { return !d; })) {
      var h = view.history[view.history.length - 1];
      hint = h.out === null ? fill(S.round_stuck, {round: h.round + 1}) : fill(S.round_over, {round: h.round + 1, name: name(h.out)});
    }
    labels.push({id: 'status', text: status, x: 14, y: 6, font_size: 18, color: over ? '#EEF0F5' : SEAT_HEX[seat]});
    if (hint) labels.push({id: 'hint', text: hint, x: 14, y: 30, font_size: 13, color: '#9AA3B8'});
    labels.push({id: 'contract', text: fill(S.meta, {round: view.round + 1, rounds: view.rounds}) + ' · ' + S['contract_' + (view.round + 1)], x: 14, y: 50, font_size: 13, color: '#C6F432'});
    var slot = 600 / n;
    for (var p = 0; p < n; p++) {
      labels.push({id: 'total-' + p, text: (p === m.my_player_index ? fill(S.you, {name: colorName(p)}) : colorName(p)) + ' ' + view.totals[p],
                   x: 10 + p * slot, y: 74, font_size: n > 4 ? 12 : 13, color: SEAT_HEX[p]});
    }
    result.scene = {pieces: pieces, targets: targets, labels: labels, controls: [], paths: []};
    result.local_state = local;
    return result;
  }
};
