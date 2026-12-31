import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, readFileSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {spawnSync} from 'node:child_process';
import {
  WalkthroughMachine, walkthroughMessage, walkthroughOf, walkthroughPlayers,
  type WalkthroughCall, type WalkthroughStep,
} from '../src/game/walkthrough';
import {rulesSource} from '../src/game/runtimeSource';

/* A two-seat game in the rules contract's shape: seats alternate, and the
 * game ends once [movesToEnd] moves have been played. Views are the seat's
 * own copy of the play log, like a real viewFor projection. */
function fakeGame(movesToEnd = 2) {
  const calls: {name: string; args: unknown[]; moveCount: number}[] = [];
  const call: WalkthroughCall = async (name, args, moveCount) => {
    calls.push({name, args, moveCount});
    if (name === 'newMatch') return {state: {plays: [] as string[]}, turn: ['walkthrough-player-1']};
    if (name === 'applyMove') {
      const [state, mover, move] = args as any[];
      const plays = [...state.plays, `${mover}:${(move as any).cell}`];
      if (plays.length >= movesToEnd) return {state: {plays}, turn: null};
      return {state: {plays}, turn: [mover === 'walkthrough-player-1' ? 'walkthrough-player-2' : 'walkthrough-player-1']};
    }
    if (name === 'viewFor') {
      const [state, id] = args as any[];
      return {plays: [...state.plays], viewer: id};
    }
    throw new Error(`unexpected call ${name}`);
  };
  return {call, calls};
}

const script: WalkthroughStep[] = [
  {text: 'Welcome', move: null},
  {text: 'First move', move: {cell: 0}},
  {text: 'Second move', move: {cell: 1}},
  {text: 'That is the game', move: null},
];

test('walkthroughOf accepts the served shape and rejects anything malformed', () => {
  assert.deepEqual(walkthroughOf({walkthrough: {steps: script}}), {steps: script});
  assert.deepEqual(
    walkthroughOf({walkthrough: {steps: [{text: 'Hi'}]}}),
    {steps: [{text: 'Hi', move: null}]});
  for (const bad of [undefined, null, {}, {steps: []}, {steps: [{move: null}]},
      {steps: [{text: ''}]}, {steps: [{text: 'Hi', move: [1]}]}, {steps: ['Hi']}])
    assert.equal(walkthroughOf({walkthrough: bad}), null, JSON.stringify(bad));
  assert.equal(walkthroughOf(null), null);
  assert.equal(walkthroughOf({}), null);
});

test('walkthrough players are the gate seats: smallest count, all human', () => {
  assert.deepEqual(walkthroughPlayers(2), [
    {id: 'walkthrough-player-1', kind: 'human', name: 'Player 1', player_index: 0},
    {id: 'walkthrough-player-2', kind: 'human', name: 'Player 2', player_index: 1},
  ]);
});

test('a machine with no steps refuses to start', () => {
  const {call} = fakeGame();
  assert.throws(() => new WalkthroughMachine([], walkthroughPlayers(2), call), /no steps/);
});

test('steps play in sequence, following the turn, and narration holds the position', async () => {
  const {call, calls} = fakeGame();
  const machine = new WalkthroughMachine(script, walkthroughPlayers(2), call);

  const first = await machine.start();
  assert.equal(first.index, 0);
  assert.equal(first.total, 6);
  assert.deepEqual(first.progress, {n: 1, total: 6});
  assert.equal(first.text, 'Welcome');
  assert.deepEqual(first.view, {plays: [], viewer: 'walkthrough-player-1'});
  assert.equal(first.moveCount, 0);
  assert.equal(first.status, 'ongoing');
  assert.ok(first.isFirst && !first.isLast);

  const caption = await machine.next();
  assert.equal(caption.text, 'First move');
  assert.equal(caption.skipAheadIndex, null);
  assert.deepEqual(caption.view.plays, []);
  assert.equal(caption.moveCount, 0);

  const second = await machine.next();
  assert.equal(second.text, null);
  assert.deepEqual(second.view.plays, ['walkthrough-player-1:0']);
  assert.equal(second.moveCount, 1);
  assert.equal(second.lastMovePlayerIndex, 0);

  const secondCaption = await machine.next();
  assert.equal(secondCaption.text, 'Second move');
  assert.deepEqual(secondCaption.progress, {n: 4, total: 6});
  assert.deepEqual(secondCaption.view.plays, ['walkthrough-player-1:0']);

  const third = await machine.next();
  // The second scripted move belongs to whoever holds the turn: seat 2.
  assert.deepEqual(third.view.plays, ['walkthrough-player-1:0', 'walkthrough-player-2:1']);
  assert.equal(third.lastMovePlayerIndex, 1);
  assert.equal(third.status, 'over');
  assert.equal(third.turn, null);

  const last = await machine.next();
  assert.equal(last.index, 5);
  assert.ok(last.isLast);
  assert.deepEqual(last.view, third.view);
  assert.equal(last.moveCount, 2);

  // Next at the end is a no-op, and every call carried the running move count.
  assert.equal((await machine.next()).index, 5);
  assert.deepEqual(calls.filter((entry) => entry.name === 'applyMove').map((entry) => entry.moveCount), [0, 1]);
});

test('stepping back restores the exact earlier snapshot without replaying moves', async () => {
  const {call, calls} = fakeGame();
  const machine = new WalkthroughMachine(script, walkthroughPlayers(2), call);
  await machine.start();
  await machine.next(); // caption, pre-move position
  const atSecond = await machine.next(); // the move itself
  const applied = () => calls.filter((entry) => entry.name === 'applyMove').length;
  assert.equal(applied(), 1);

  const backOne = await machine.back();
  assert.equal(backOne.index, 1);
  assert.equal(backOne.text, 'First move');
  assert.deepEqual(backOne.view.plays, []);
  const backTwo = await machine.back();
  assert.equal(backTwo.index, 0);
  assert.deepEqual(backTwo.view.plays, []);
  assert.equal((await machine.back()).index, 0);

  // Forward again comes from the kept snapshots: no move is re-run, so a
  // random draw could never come up different the second time.
  const forward = await machine.next();
  assert.equal(forward.index, 1);
  assert.deepEqual(await machine.next(), atSecond);
  assert.equal(applied(), 1);
});

test('a move scripted after the game ends fails, naming its step', async () => {
  const {call} = fakeGame(2);
  const machine = new WalkthroughMachine(
    [{text: 'One', move: {cell: 0}}, {text: 'Two', move: {cell: 1}}, {text: 'Three', move: {cell: 2}}],
    walkthroughPlayers(2), call);
  await machine.start(); // caption
  await machine.next(); // move one
  await machine.next(); // caption
  await machine.next(); // move two ends the game
  await machine.next(); // preview of the invalid final move
  await assert.rejects(() => machine.next(), /after the game has ended/);
  // The machine stays on the last good step.
  assert.equal(machine.current()?.moveCount, 2);
});

test('blurbs resolve through the injected translator', async () => {
  const {call} = fakeGame();
  const machine = new WalkthroughMachine(script, walkthroughPlayers(2), call,
    (source) => ({Welcome: 'Bienvenue'} as Record<string, string>)[source] ?? source);
  assert.equal((await machine.start()).text, 'Bienvenue');
  assert.equal((await machine.next()).text, 'First move');
});

test('walkthrough navigation sends match-history positions for both seats in both directions', async () => {
  const {call} = fakeGame();
  const players = walkthroughPlayers(2);
  const machine = new WalkthroughMachine(script, players, call);
  const frames = [await machine.start(), await machine.next(), await machine.next(),
    await machine.next(), await machine.back(), await machine.back(), await machine.back(), await machine.next()];
  const messages = frames.map(frame => walkthroughMessage(players, frame, {}, 'en', 'ltr'));
  assert.deepEqual(messages.map(message => message.replay),
    [0, 0, 1, 1, 1, 0, 0, 0].map(index => ({index, total: 2})));
  assert.deepEqual(messages.map(message => message.last_move_player_index), [null, null, 0, 0, 0, null, null, null]);
});

test('the presentation message watches seat 0 and never offers a move', async () => {
  const {call} = fakeGame();
  const players = walkthroughPlayers(2);
  const machine = new WalkthroughMachine(script, players, call);
  await machine.start();
  await machine.next(); // caption first
  const step = await machine.next(); // then its move
  const message = walkthroughMessage(players, step, {title: 'Fixture'}, 'en', 'ltr');
  assert.equal(message.type, 'state_changed');
  assert.equal(message.my_player_index, 0);
  assert.equal(message.acting_for_player_index, null);
  assert.equal(message.status, 'ongoing');
  assert.equal(message.move_count, 1);
  assert.equal(message.last_move_player_index, 0);
  assert.deepEqual(message.turn_of_player_indices, [1]);
  assert.deepEqual(message.view, step.view);
  assert.deepEqual((message.players as any[]).map((player) => player.player_id),
    ['walkthrough-player-1', 'walkthrough-player-2']);

  await machine.next(); // final caption
  const end = await machine.next(); // finishing move
  const finalMessage = walkthroughMessage(players, end, {}, 'ar', 'rtl');
  assert.equal(finalMessage.status, 'over');
  assert.equal(finalMessage.end_reason, 'finished');
  assert.deepEqual(finalMessage.turn_of_player_indices, []);
});

/* The same call contract the app fills with executeGame, backed here by
 * the native QuickJS runtime the shared tests compile: the machine steps
 * the bundled game's real server_code, with the gate's fixed seed and
 * frozen clock, and the views are the game's own viewFor projections. */
test('the machine plays a real game package through the native rules runtime', {timeout: 60000}, async () => {
  if (process.platform === 'win32') return;
  const temporary = mkdtempSync(join(tmpdir(), 'buildplay-walkthrough-'));
  try {
    const base = resolve(import.meta.dirname, '../modules/game-runtime/cpp');
    const binary = join(temporary, 'runtime');
    const compilation = spawnSync(process.env.CC || 'cc', ['-O1', '-std=gnu11', '-D_GNU_SOURCE', '-DCONFIG_VERSION="2025-09-13"', '-I', base,
      resolve(import.meta.dirname, 'native/runtime_cli.c'), join(base, 'buildplay_runtime.c'),
      ...['quickjs', 'cutils', 'libregexp', 'libunicode', 'dtoa'].map((name) => join(base, `quickjs/${name}.c`)), '-lm', '-o', binary],
      {encoding: 'utf8', timeout: 45000});
    assert.equal(compilation.status, 0, compilation.stderr);
    const run = (source: string): string => {
      const response = spawnSync(binary, {input: source, encoding: 'utf8', timeout: 5000});
      assert.equal(response.status, 0, response.stderr);
      const boundary = response.stdout.indexOf('\n');
      assert.equal(response.stdout.slice(0, boundary), '0', response.stdout.slice(boundary + 1));
      return response.stdout.slice(boundary + 1);
    };
    const game = JSON.parse(readFileSync(resolve(import.meta.dirname, '../src/core/bundled-tictactoe.json'), 'utf8'));
    const players = walkthroughPlayers(Math.min(...game.allowed_player_counts));
    const call: WalkthroughCall = async (name, args, moveCount) => {
      const value = JSON.parse(run(rulesSource(game, name, args, {
        players: players.map((player) => ({
          id: player.id, kind: player.kind, active: true,
          display_name: player.name, picture_url: '', max_loss: 0,
        })),
        pot: 0, move_count: moveCount,
      }, 0, 0)));
      if (!value || value.ok !== true) throw new Error(value?.message || 'Local game rules failed');
      return value.result;
    };
    const script = walkthroughOf(game)!.steps;
    const machine = new WalkthroughMachine(script, players, call);
    const empty = await machine.start();
    assert.deepEqual(empty.view.board, Array(9).fill(-1));
    await machine.next(); // caption first, board still empty
    const firstMove = await machine.next();
    assert.equal(firstMove.view.board[4], 0);
    for (let index = 2; index < machine.total; index++) await machine.next();
    const won = machine.current()!;
    assert.deepEqual(won.view.board, [1, -1, 0, 0, 0, 0, 1, 1, -1]);
    assert.equal(won.view.winner, 0);
    assert.equal(won.status, 'over');
    assert.ok(won.isLast);

    // The fixed seed tells the same story on a second run.
    const replay = new WalkthroughMachine(script, players, call);
    await replay.start();
    for (let index = 0; index < replay.total - 1; index++) await replay.next();
    assert.deepEqual(replay.current()?.view, won.view);
  } finally { rmSync(temporary, {recursive: true, force: true}); }
});


test('skipping from the opening explanation applies and caches every move before the next one', async () => {
  const {call, calls} = fakeGame(3);
  const players = walkthroughPlayers(2);
  const machine = new WalkthroughMachine([
    {text: 'Opening', move: {cell: 0}}, {move: {cell: 1}},
    {text: 'Last move', move: {cell: 2}}, {text: 'End'},
  ], players, call);
  const opening = await machine.start();
  assert.equal(opening.total, 6);
  assert.deepEqual(opening.progress, {n: 1, total: 3});
  assert.equal(opening.skipAheadIndex, 3);
  const preview = await machine.seek(opening.skipAheadIndex);
  assert.equal(preview.text, 'Last move');
  assert.deepEqual(preview.progress, {n: 2, total: 3});
  assert.equal(preview.skipAheadIndex, null);
  assert.deepEqual(preview.view.plays, ['walkthrough-player-1:0', 'walkthrough-player-2:1']);
  assert.deepEqual(walkthroughMessage(players, preview, {}, 'en', 'ltr').replay, {index: 2, total: 3});

  const silent = await machine.back();
  assert.equal(silent.progress, null);
  assert.equal(silent.skipAheadIndex, null);
  assert.equal(silent.moveCount, 2);
  assert.equal((await machine.back()).moveCount, 1);
  assert.deepEqual(await machine.seek(0), opening);
  assert.deepEqual(await machine.seek(opening.skipAheadIndex), preview);
  const end = await machine.seek(machine.total - 1);
  assert.deepEqual(end.progress, {n: 3, total: 3});
  assert.deepEqual(calls.filter(entry => entry.name === 'applyMove').map(entry => entry.moveCount), [0, 1, 2]);
});

test('the last silent move counts once and is not a shortcut to an explanation', async () => {
  const {call} = fakeGame(3);
  const machine = new WalkthroughMachine([
    {text: 'Watch'}, {text: 'Play', move: {cell: 0}}, {move: {cell: 1}}, {move: {cell: 2}},
  ], walkthroughPlayers(2), call);
  const opening = await machine.start();
  assert.deepEqual(opening.progress, {n: 1, total: 3});
  assert.equal(opening.skipAheadIndex, null);
  const play = await machine.next();
  assert.equal(play.skipAheadIndex, null);
  const end = await machine.seek(machine.total - 1);
  assert.deepEqual(end.progress, {n: 3, total: 3});
  assert.equal(end.skipAheadIndex, null);
});

test('silent moves end at a preview of the finishing move', async () => {
  const {call} = fakeGame(5);
  const steps = [{text:'Aim for five.'}, ...[1,2,3].map(cell=>({text:'Play '+cell,move:{cell}})),
    {move:{cell:4}}, {text:'The fifth move will finish.',move:{cell:5}}];
  const machine = new WalkthroughMachine(walkthroughOf({walkthrough:{steps}})!.steps, walkthroughPlayers(2), call);
  assert.deepEqual((await machine.start()).progress, {n: 1, total: 6});
  assert.equal((await machine.seek(5)).skipAheadIndex, 8);
  const silent = await machine.seek(7);
  assert.equal(silent.text,null);
  assert.deepEqual(machine.silentRange(7),{start:5,end:7});
  assert.equal(machine.nextCaptionIndex(7),8);
  assert.equal(machine.nextCaptionIndex(8),9);
  const preview = await machine.next();
  assert.deepEqual(preview.progress, {n: 5, total: 6});
  assert.equal(preview.moveCount,4);
  assert.equal(preview.status,'ongoing');
  assert.equal(preview.text,'The fifth move will finish.');
  const finished = await machine.next();
  assert.deepEqual(finished.progress, {n: 6, total: 6});
  assert.equal(finished.status,'over');
  assert.equal(finished.moveCount,5);
  assert.ok(finished.isLast);
  assert.deepEqual(await machine.back(),preview);
});

import {exampleCaption, matchesAnswer, tutorialScript, tutorialSession} from '../src/game/tutorial';
import type {GameSpec} from '../src/game/types';

test('standalone exercises open on older packages without a walkthrough', async () => {
  const {call, calls} = fakeGame();
  const spec = {} as GameSpec;
  const lesson = {declarative_ui: spec, steps: [{text: 'Pick the center', view: {}, answer: {cell: 4}}]};
  const walk = tutorialScript({interactive_tutorial: lesson});
  assert.ok(walk);
  const session = tutorialSession(lesson, walk, 2, spec, call, 'en', 'ltr', {}, source => source);
  const frame = await session.frame(0, false, () => true);
  assert.equal(frame.text, 'Pick the center');
  assert.deepEqual(frame.answer, {cell: 4});
  assert.equal(calls.length, 0);
  assert.equal(tutorialScript({interactive_tutorial: {...lesson, examples: [1]}}), null);
});

test('tutorial openings never borrow narration from a later position', async () => {
  const {call} = fakeGame();
  const steps = [{text: 'Take a corner', move: {cell: 0}}, {text: 'Now the corner is occupied'},
    {text: 'Reply', move: {cell: 1}}];
  const start = (steps: WalkthroughStep[]) => tutorialSession(undefined, {steps}, 2, {} as GameSpec,
    call, 'en', 'ltr', {}, source => source).frame(0, false, () => true);
  const demo = await start(steps);
  assert.equal(demo.text, 'Take a corner');
  assert.equal(demo.message.move_count, 1);
  const goal = await start([{text: 'Make a line'}, ...steps]);
  assert.equal(goal.text, 'Make a line');
  assert.equal(goal.message.move_count, 0);
});

test('a lesson can combine independent scenes with practice from another seat', async () => {
  const {call, calls} = fakeGame();
  const spec = {} as GameSpec;
  const session = tutorialSession({declarative_ui: spec, steps: [
    {text: 'Look', view: {isolated: true}},
    {text: 'Move', view: {isolated: true}, answer: {to: 1}},
  ], examples: [2]}, {steps: script}, 2, spec, call, 'en', 'ltr', {}, source => source);
  const alive = () => true;
  assert.equal(session.total, 4);
  assert.equal((await session.frame(0, false, alive)).message.acting_for_player_index, null);
  assert.deepEqual((await session.frame(1, false, alive)).answer, {to: 1});
  assert.equal(calls.length, 0);
  const demo = await session.frame(2, false, alive);
  assert.equal(demo.message.move_count, 2);
  const frame = await session.frame(3, false, alive);
  assert.equal(frame.message.move_count, 1);
  assert.equal(frame.message.acting_for_player_index, 1);
  assert.equal(frame.message.my_player_index, 1);
  assert.deepEqual(frame.message.view, {plays: ['walkthrough-player-1:0'], viewer: 'walkthrough-player-2'});
  assert.deepEqual(frame.answer, {cell: 1});
  assert.equal((await session.frame(3, true, alive)).message.acting_for_player_index, null);
});

test('tutorial answers ignore object order but retain paths, types and extra fields', () => {
  const answer = {at: 2, route: [{from: 1}, 3]};
  assert.ok(matchesAnswer({route: [{from: 1}, 3], at: 2}, answer));
  assert.ok(!matchesAnswer({...answer, route: [3, {from: 1}]}, answer));
  assert.ok(!matchesAnswer({...answer, at: '2'}, answer));
  assert.ok(!matchesAnswer({...answer, extra: null}, answer));
});

test('practice keeps explanations and drops generated action logs in the learner’s language', () => {
  const source = 'Player 1 · Piece at row 15, column 6 → Jump to row 13, column 7\nJump over a neighbor.';
  assert.equal(exampleCaption(source, source), 'Jump over a neighbor.');
  assert.equal(exampleCaption(source, 'Ficha en la fila 15 → Fila 13\nSalta sobre una ficha.'), 'Salta sobre una ficha.');
  const inline = 'Player 1 · Pick St. James → Build. Add a house to collect rent.';
  assert.equal(exampleCaption(inline, inline), 'Add a house to collect rent.');
  const numbered = 'Play at position 2. Start a line of three.';
  assert.equal(exampleCaption(numbered, numbered), 'Start a line of three.');
  const caption = 'Choose the middle of the top row. It blocks the diagonal.';
  assert.equal(exampleCaption(caption, caption), caption);
});

test('a number within a practice instruction does not turn the sentence into a move log', async () => {
  const {call} = fakeGame();
  const source = 'Move the pawn 2 spaces forward. This opens the diagonal.';
  const translated = 'Avanza el peón dos casillas. Así se abre la diagonal.';
  const session = tutorialSession({examples:[1]}, {steps:[{text:source, move:{cell:2}}]},
    2, {} as GameSpec, call, 'es', 'ltr', {}, () => translated);
  assert.equal((await session.frame(0, false, () => true)).text, translated);
  assert.equal((await session.frame(1, false, () => true)).text, translated);
});

test('the first diagram introduces the goal without adding a page', async () => {
  const {call} = fakeGame();
  const spec = {} as GameSpec;
  const session = tutorialSession({declarative_ui: spec, steps: [{text: 'Look here.', view: {}}], examples: [1]},
    {steps: script}, 2, spec, call, 'en', 'ltr', {}, source => source);
  assert.equal(session.total, 3);
  assert.equal((await session.frame(0, false, () => true)).text, 'Welcome\n\nLook here.');
});

test('a lesson can replace the entire move log with instructions about visible pieces', async () => {
  const {call} = fakeGame();
  const source = 'Player 1 · Cell 5\nTake the center.';
  const copy = 'Tap the middle square. It belongs to four lines.';
  const session = tutorialSession({examples:[1], translations:{en:{[source]:copy}}},
    {steps:[{text:source, move:{cell:4}}]}, 2, {} as GameSpec, call, 'en', 'ltr', {}, () => copy);
  assert.equal((await session.frame(1, false, () => true)).text, copy);
});
