const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {mkdtemp, rm, writeFile} = require('node:fs/promises');
const {tmpdir} = require('node:os');
const path = require('node:path');
const {test} = require('node:test');

const match = 'a'.repeat(20);
const other = 'b'.repeat(20);
const local = {kind: 'setup', mode: 'computer', players: 2, seats: 1, allowed: [1]};
const online = {...local, mode: 'multiplayer', seats: 2, allowed: [1, 2]};
const finish = {kind: 'match_finished', match, mode: local.mode, seats: 2, moves: 5,
  seat: 1, sequence: 1, status: 'over', operation: 'sync', outcome: 'win'};
const move = {...finish, mode: online.mode, operation: 'move', seat: 2};
const update = {kind: 'match_update', match, mode: online.mode, seats: 2, moves: 2,
  seat: 1, sequence: 1, status: 'ongoing', operation: 'move'};

async function fixture(t, viewers = [1]) {
  const {verifySmokeCapture} = await import('../../audit/blind-play-evidence.mjs');
  const directory = await mkdtemp(path.join(tmpdir(), 'blind-smoke-'));
  t.after(() => rm(directory, {recursive: true, force: true}));
  const frames = [];
  for (const [index, seat] of viewers.entries()) {
    const ordinal = index + 1;
    const sequence = ordinal * 2;
    const image = `frame-${String(ordinal).padStart(5, '0')}.jpg`;
    const bytes = Buffer.from(`frame ${ordinal}`);
    await writeFile(path.join(directory, image), bytes);
    const digest = createHash('sha256').update(bytes).digest('hex');
    if (index) frames.push({kind: 'switch_seat', seat, sequence: sequence - 1});
    frames.push({kind: 'observation', seat, sequence, ordinal, image, digest, metadata_synchronized: true},
      {kind: 'finished_board', match, seat, sequence, ordinal, image});
  }
  return {frames, verify: (events, expected = true) => verifySmokeCapture(directory, events, expected)};
}

test('smoke requires one original terminal receipt even if duplicates have the same match', async t => {
  const {frames, verify} = await fixture(t);
  await assert.rejects(verify([local, finish, finish, ...frames]), /number of finish receipts/);
  await assert.rejects(verify([local, {...finish, moves: 0}, finish, ...frames]), /number of finish receipts/);
  await assert.rejects(verify([local, finish, ...frames, {...finish, outcome: 'draw'}]), /number of finish receipts/);
  await assert.rejects(verify([local, finish, frames[0]]), /Missing final board/);
  await assert.rejects(verify([local, finish, frames[0], {...frames[1], match: other}]), /finished match/);
  await assert.rejects(verify([local, ...frames, finish]), /finished match/);
});

test('smoke checks terminal operations and outcomes while allowing a new Computer opening', async t => {
  const {frames, verify} = await fixture(t);
  const rematch = {...update, mode: local.mode, operation: 'sync', match: other, moves: 0, sequence: 3};
  const capture = await verify([local, finish, ...frames, rematch]);
  assert.deepEqual(capture.milestones.map(board => board.match), [match]);
  const pass = {...local, mode: 'pass_and_play'};
  await verify([pass, {...finish, mode: pass.mode, outcome: 'draw'}, ...frames]);
  for (const change of [{operation: 'move'}, {operation: 'join'}, {outcome: 'ongoing'}, {status: 'ongoing'}]) {
    await assert.rejects(verify([local, {...finish, ...change}, ...frames]), /finish receipt|finished match/);
  }
  await assert.rejects(verify([online, {...move, operation: 'sync'}, ...frames]), /Invalid finish receipt/);
});

test('one multiplayer finish supports multiple viewers and a different responding seat', async t => {
  const {frames, verify} = await fixture(t, [1, 2]);
  const capture = await verify([online, update, move, ...frames]);
  assert.deepEqual(capture.milestones.map(board => board.seat), [1, 2]);
  await assert.rejects(verify([online, {...update, match: other}, move, ...frames]), /Mismatched multiplayer/);
});

test('saved segments stay nonterminal and a resumed finish advances the saved match', async t => {
  const {frames, verify} = await fixture(t);
  const saved = {kind: 'checkpoint_saved', segment: 1, match, moves: 2};
  const prefix = [online, update, frames[0], saved];
  await verify(prefix, false);
  await assert.rejects(verify(prefix), /number of finish receipts/);
  await assert.rejects(verify([...prefix, move], false), /number of finish receipts/);
  for (const change of [{status: 'over'}, {outcome: 'win'}]) {
    await assert.rejects(verify([online, {...update, ...change}, frames[0]], false), /terminal match update/);
  }
  const resumed = {...saved, kind: 'checkpoint_resumed', segment: 2};
  await verify([online, resumed, move, ...frames]);
  for (const change of [{match: other}, {moves: move.moves}]) {
    await assert.rejects(verify([online, {...resumed, ...change}, move, ...frames]), /Mismatched resumed/);
  }
});
