const assert = require('node:assert/strict');
const {test} = require('node:test');
const {runInNewContext} = require('node:vm');

test('host receipts identify refused broker attempts without copying private arguments', async () => {
  const {identifyHostCommand} = await import('../../audit/blind-play-host.mjs');
  const identify = command => identifyHostCommand(command, 2, [1, 2]);
  assert.deepEqual(identify({action: 'tap', x: -2, y: 30, seat: 1}),
    {command: 'tap', command_seat: 2, active: true});
  assert.deepEqual(identify({action: 'probe_waiting_seat', seat: 1}),
    {command: 'probe_waiting_seat', command_seat: 1, active: true});
  assert.equal(identify({action: 'switch_seat', seat: 3}), null);
  assert.equal(identify({action: 'unknown'}), null);
});

test('disposable review refuses a missing or altered interactive lesson', async t => {
  const {validateLoadedGame} = await import('../../audit/blind-play-host.mjs');
  const game = {id: 'fixture', version: 1};
  const lesson = {examples: [1, 2], translations: {es: {Select: 'Elige'}}};
  const expected = {...game, interactive_tutorial: lesson};
  let loaded = {...game, interactive_tutorial: null};
  t.mock.method(globalThis, 'fetch', async url => {
    assert.equal(url, 'https://fixture.invalid/games/fixture/versions/1');
    return Response.json(loaded);
  });
  const check = candidate => validateLoadedGame('https://fixture.invalid', candidate);
  await check(game);
  await assert.rejects(check(expected), /Blind play request unavailable/);
  loaded = expected;
  await check(expected);
  await assert.rejects(check(game), /Blind play request unavailable/);
  loaded = {...expected, version: 2};
  await assert.rejects(check(expected), /Blind play request unavailable/);
  loaded = {...game, interactive_tutorial: {...lesson, examples: [2, 1]}};
  await assert.rejects(check(expected), /Blind play request unavailable/);
});

async function turnProbe(ariaLabel) {
  const {visibleTurnReady} = await import('../../audit/blind-play-observation.mjs');
  const box = {left: 0, top: 0, right: 100, bottom: 20, width: 100, height: 20};
  const visible = {checkVisibility: () => true, getBoundingClientRect: () => box};
  const children = {};
  let modals = [];
  const nodes = {
    '[data-testid="game-stage"]': {...visible, closest: () => null, querySelector: selector => children[selector] ?? null},
    '[data-testid="history-status"]': {...visible, getAttribute: () => ariaLabel, textContent: 'Player 2'},
  };
  const check = runInNewContext(`(${visibleTurnReady})`, {
    document: {
      querySelector: selector => nodes[selector] ?? modals.find(modal => modal.matches(selector)) ?? null,
      querySelectorAll: selector => modals.filter(modal => modal.matches(selector)),
    },
    innerWidth: 390, innerHeight: 844,
  });
  return {
    check,
    setTurn(label, pending) {
      ariaLabel = label;
      nodes['[data-testid="board-input-pending"]'] = pending ? visible : null;
    },
    setSending(active) {
      children['[data-testid="sending-move"]'] = active ? visible : null;
    },
    setBoardInert(active) {
      children[':scope > [inert]'] = active ? visible : null;
    },
    setDialog(open, active = open, painted = true) {
      modals = open ? [{
        ...visible,
        checkVisibility: ({opacityProperty}) => painted || !opacityProperty,
        matches: selector => selector === '[aria-modal="true"]' ||
          (active && selector === '[role="dialog"][aria-modal="true"]'),
      }] : [];
    },
    setFinished() {
      nodes['[data-testid="finished-board-actions"]'] = visible;
    },
  };
}

test('blind account names stay distinct from randomized board positions', async () => {
  const {participantName} = await import('../../audit/blind-play-observation.mjs');
  const names = Array.from({length: 10}, (_, index) => participantName(index + 1));
  assert.equal(new Set(names).size, 10);
  assert(names.every(name => !/^Player \d+$/.test(name)));
  const {check} = await turnProbe('Current turn · Guest B');
  assert.equal(check(participantName(2)), true);
  assert.equal(check(participantName(1)), false);
  assert.equal(check('Player 2'), false);
});

test('the readiness probe recognizes each simultaneous turn by full player name', async () => {
  const {check} = await turnProbe('Current turn · Player 2, Player 10');
  assert.equal(check('Player 2'), true);
  assert.equal(check('Player 10'), true);
  assert.equal(check('Player 1'), false);
});

test('an invited turn arriving during frame enumeration gets a fresh observation for that seat', async () => {
  const {observeSession} = await import('../../audit/blind-play-host.mjs');
  const {recheckTurnObservation, visibleFrame} = await import('../../audit/blind-play-observation.mjs');
  const {check, setTurn} = await turnProbe('Waiting for Player 1');
  const ready = () => check({player: 'Player 2', activeOnly: true});
  const milestones = () => ({activeTurn: ready() ? 2 : null});
  const url = () => 'https://example.test/portal#match=invited';
  const frame = {
    url, isDetached: () => false,
    evaluate(probe) {
      assert.equal(probe, visibleFrame);
      return {text: ready() ? 'Current turn · Player 2' : 'Waiting for Player 1',
        controls: [{label: 'Cell 1', disabled: !ready()}], documentEpoch: 1, layout: [0, 0, 390, 844]};
    },
  };
  let captures = 0;
  const page = {
    url, mainFrame: () => frame, viewportSize: () => ({width: 390, height: 844}),
    locator: () => ({elementHandles() {
      setTurn('Current turn · Player 2', false);
      return [];
    }}),
    screenshot() { captures++; return Buffer.from('active board'); },
  };
  const initial = await observeSession({page}, milestones);
  assert.equal(initial.synchronized, false);
  assert.equal(await recheckTurnObservation(page, initial, milestones, 1), null);
  const settled = await recheckTurnObservation(page, initial, milestones, 2);
  assert.equal(captures, 2);
  assert.equal(settled?.synchronized, true);
  assert.equal(settled.text, 'Current turn · Player 2');
  assert.equal(settled.controls[0].disabled, false);
  assert.equal(settled.milestones.activeTurn, 2);
});

test('a stable Computer opening waits through the computer turn and the input lock', async t => {
  const {visibleFrame, visibleTurnReady, waitForComputerStage} = await import('../../audit/blind-play-observation.mjs');
  const {check, setTurn} = await turnProbe('Current turn · Computer 1');
  const readiness = [], samples = [], targets = [];
  // At 100 ms per probe the lock interrupts the 150 ms stability window.
  // Identical samples on either side of the lock must not settle the board.
  t.mock.method(performance, 'now', () => readiness.length * 100);
  await waitForComputerStage({
    viewportSize: () => ({width: 390, height: 844}),
    async evaluate(probe, arg) {
      if (probe === visibleFrame) {
        samples.push(readiness.length);
        // Input locks again just after the first human sample. The rendered
        // controls stay identical across the interruption.
        if (samples.length === 1) setTurn('Current turn · Guest A', true);
        return {text: 'Board', controls: []};
      }
      if (probe !== visibleTurnReady) return true; // Stable stage bounds.
      targets.push(arg);
      const ready = check(arg);
      readiness.push(ready);
      // The human account is Guest A even when seated second.
      setTurn('Current turn · Guest A', readiness.length === 1);
      return ready;
    },
  });
  assert.deepEqual(readiness.slice(0, 5), [false, false, true, false, true]);
  assert(targets.every(arg => arg.player === 'Guest A' && arg.activeOnly));
  assert.deepEqual(samples, [3, 5, 6, 7]);
  assert.equal(readiness.length, samples.at(-1) + 1, 'Recheck the lock after sampling');
});

test('an online board remains unavailable until its move submission clears', async () => {
  const {check, setSending} = await turnProbe('Current turn · Player 2');
  setSending(true);
  assert.equal(check('Player 2'), false);
  setSending(false);
  assert.equal(check('Player 2'), true);
});

test('a move hint locks the online board without changing the current turn', async () => {
  const {check, setBoardInert} = await turnProbe('Current turn · Player 2');
  assert.equal(check('Player 2'), true);
  setBoardInert(true);
  assert.equal(check('Player 2'), false);
  setBoardInert(false);
  assert.equal(check('Player 2'), true);
});

test('an online board and its result remain unavailable while a Portal dialog blocks input', async () => {
  const {check, setDialog, setFinished} = await turnProbe('Current turn · Player 2');
  assert.equal(check('Player 2'), true);
  setDialog(true);
  assert.equal(check('Player 2'), false);
  setFinished();
  assert.equal(check('Player 1'), false);
  setDialog(false);
  assert.equal(check('Player 1'), true);
});

test('a transparent Portal modal blocks turns from the start of its opening animation', async () => {
  const {check, setDialog} = await turnProbe('Current turn · Player 2');
  assert.equal(check('Player 2'), true);
  setDialog(true, false, false);
  assert.equal(check('Player 2'), false);
  setDialog(true, false);
  assert.equal(check('Player 2'), false);
  setDialog(false);
  assert.equal(check('Player 2'), true);
});

test('the smoke reviewer accepts a recapture only when the skipped frame was archived without delivery', async () => {
  const {checkObservationOrdinal} = await import('../../audit/blind-play-smoke.mjs');
  const view = {seat: 2, ordinal: 3};
  const disputed = {kind: 'observation', seat: 2, ordinal: 2, delivered: false};
  await checkObservationOrdinal(1, view, async () => [disputed]);
  await assert.rejects(checkObservationOrdinal(1, view, async () => []), /must be archived/);
  await assert.rejects(checkObservationOrdinal(1, view, async () => [{...disputed, delivered: true}]));
});
