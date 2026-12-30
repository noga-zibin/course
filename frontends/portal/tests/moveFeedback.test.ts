import {test} from 'node:test';
import assert from 'node:assert/strict';
import {animateMoveScene, moveSoundForScene} from '../src/game/moveFeedback';
import type {GameSpec, Piece} from '../src/game/types';

const spec: GameSpec = {
  format: 'buildplay-ui', version: 1, viewport: {width: 300, height: 200}, ui_code: '',
  boards: [{id: 'main', kind: 'zone', width: 300, height: 200}],
  piece_types: {red: {shape: 'card'}, blue: {shape: 'card'}},
};
const slot: Piece = {id: 'slot', type: 'red', board: 'main', position: {x: 60, y: 80}, actions: ['tap']};

test('a face-up card replacing another in a tappable slot appears without a flip or pulse', () => {
  const explicit: Piece = {...slot, face: 'front'};
  for (const card of [slot, explicit]) {
    const before = {pieces: [card]};
    const after = {pieces: [{...card, type: 'blue'}]};
    assert.deepEqual(animateMoveScene(spec, before, after, 1), after);
    assert.equal(moveSoundForScene(spec, before, after), 'card');
  }
});

test('revealing a card still flips it and an authored flip keeps its timing', () => {
  const reveal = animateMoveScene(spec, {pieces: [{...slot, face: 'back'}]}, {pieces: [slot]}, 1);
  assert.equal(reveal.pieces?.[0].animation?.kind, 'flip');
  const authored: Piece = {...slot, type: 'blue', animation: {kind: 'flip', key: 'turn', duration_ms: 250}};
  const changed = animateMoveScene(spec, {pieces: [slot]}, {pieces: [authored]}, 2);
  assert.deepEqual(changed.pieces?.[0], authored);
});
