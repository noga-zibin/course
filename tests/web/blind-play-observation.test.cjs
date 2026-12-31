const assert = require('node:assert/strict');
const {test} = require('node:test');
const {runInNewContext} = require('node:vm');

async function turnProbe(ariaLabel) {
  const {visibleTurnReady} = await import('../../audit/blind-play-observation.mjs');
  const box = {left: 0, top: 0, right: 100, bottom: 20, width: 100, height: 20};
  const visible = {checkVisibility: () => true, getBoundingClientRect: () => box};
  const children = {};
  let modals = [];
  const nodes = {
    '[data-testid="game-stage"]': {...visible, querySelector: selector => children[selector] ?? null},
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

test('the readiness probe recognizes each simultaneous turn by full player name', async () => {
  const {check} = await turnProbe('Current turn · Player 2, Player 10');
  assert.equal(check('Player 2'), true);
  assert.equal(check('Player 10'), true);
  assert.equal(check('Player 1'), false);
});

test('a stable Computer opening waits through the computer turn and the input lock', async () => {
  const {visibleFrame, visibleTurnReady, waitForComputerStage} = await import('../../audit/blind-play-observation.mjs');
  const {check, setTurn} = await turnProbe('Current turn · Computer 1');
  const readiness = [];
  await waitForComputerStage({
    viewportSize: () => ({width: 390, height: 844}),
    async evaluate(probe, arg) {
      if (probe === visibleFrame) return {text: 'Board', controls: []};
      if (probe !== visibleTurnReady) return true; // Stable stage bounds.
      const ready = check(arg);
      readiness.push(ready);
      // The human account is Player 1 even when seated second.
      setTurn('Current turn · Player 1', readiness.length === 1);
      return ready;
    },
  });
  assert.deepEqual(readiness, [false, false, true]);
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
