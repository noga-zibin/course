const assert = require('node:assert/strict');
const {test} = require('node:test');
const {auditRosters, tapButtonName} = require('../../audit/game-chaos.cjs');

test('online taps use only multiplayer counts while ordinary audits retain solo play', () => {
  const game = {id: 'fixture', allowed_player_counts: [1, 2, 4], supported_match_kinds: ['pass_and_play', 'multiplayer']};
  assert.deepEqual(auditRosters(game, true, true), [2, 4]);
  assert.deepEqual(auditRosters(game, true, false), [2]);
  assert.deepEqual(auditRosters(game, false, true), [1, 2, 4]);
  assert.throws(() => auditRosters({...game, allowed_player_counts: [1]}, true, true), /No multiplayer roster/);
});

test('only tappable pieces with the requested name contribute to the tap index', () => {
  const name = tapButtonName('Card  (1)');
  const buttons = ['Card (1): Move', 'Card (1): blue: Select', 'Card 1: Select',
    'Card (1): Select, blue: Select', 'Card (1): Select', 'Card (1): Select, Move, Rotate'];
  assert.deepEqual(buttons.filter(text => name.test(text)), ['Card (1): Select', 'Card (1): Select, Move, Rotate']);
});
