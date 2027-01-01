// Deterministic real-browser capture boundaries for the trusted observation host.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtemp, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {chromium} from 'playwright';
import {verifyCapturedFrames} from './blind-play-evidence.mjs';
import {
  computerDifficultyTargets, liveFinishedPosition, observeSession, perform, verifiedFinishReader,
} from './blind-play-host.mjs';
import {
  observePage, recheckTerminalObservation, recheckTurnObservation, recheckWalkthroughObservation,
  visibleFrame, visibleTurnReady, visibleWalkthroughEnd,
} from './blind-play-observation.mjs';

async function checkFrameEvidence(disputed, walkthrough, terminal) {
  const evidence = await mkdtemp(path.join(tmpdir(), 'blind-play-frames-'));
  const digest = bytes => createHash('sha256').update(bytes).digest('hex');
  async function save({screenshot, synchronized, width, height, text, controls}, ordinal, sequence) {
    const image = `frame-${String(ordinal).padStart(5, '0')}.jpg`;
    await writeFile(path.join(evidence, image), screenshot, {flag: 'wx', mode: 0o600});
    return {kind: 'observation', seat: 1, sequence, ordinal, image, digest: digest(screenshot),
      metadata_synchronized: synchronized, width, height, text, controls};
  }
  try {
    const setup = {kind: 'setup', mode: 'computer', players: 2, seats: 1, allowed: [1]};
    // A withheld capture and its replacement can have identical pixels.
    const withheld = {...await save(disputed, 1, 1), delivered: false};
    const recovered = await save(walkthrough, 2, 1);
    const lesson = {kind: 'walkthrough_finished', seat: 1, sequence: 1, ordinal: 2, image: recovered.image};
    const partial = [setup, withheld, recovered, lesson];
    const firstMilestone = {...lesson, digest: recovered.digest};
    assert.deepEqual(await verifyCapturedFrames(evidence, partial), {
      observations: 2, delivered: 1, milestones: [firstMilestone],
    });

    const tap = {kind: 'gesture', seat: 1, sequence: 2, input: {action: 'tap', x: 195, y: 422}};
    const match = digest('synthetic-match').slice(0, 20);
    const result = {kind: 'match_finished', match, mode: 'computer', seats: 2, moves: 9,
      status: 'over', sequence: 2, seat: 1, operation: 'sync', outcome: 'draw'};
    const final = await save(terminal, 3, 3);
    const board = {kind: 'finished_board', match, seat: 1, sequence: 3, ordinal: 3, image: final.image};
    const verify = (...tail) => verifyCapturedFrames(evidence, [...partial, tap, ...tail]);
    assert.deepEqual(await verify(result, final, board), {
      observations: 3, delivered: 2, milestones: [
        firstMilestone, {...board, digest: final.digest, moves: 9, outcome: 'draw'},
      ],
    });
    for (const change of [{image: recovered.image}, {sequence: 2}, {seat: 2}]) {
      await assert.rejects(verify(result, final, {...board, ...change}), /capture milestone/);
    }
    await assert.rejects(verify(result, {...final, digest: recovered.digest}, board), /checksum mismatch/);
    await assert.rejects(verify(final, board), /finished match/);
    await assert.rejects(verifyCapturedFrames(evidence, partial), /Unaccounted capture file/);
    await assert.rejects(verifyCapturedFrames(evidence, [
      setup, withheld, {...lesson, ordinal: 1, image: withheld.image}, recovered, tap, result, final, board,
    ]), /disputed frame replacement/);
  } finally {
    await rm(evidence, {recursive: true, force: true});
  }
}

const browser = await chromium.launch({args: ['--no-sandbox']});
try {
  async function reviewerPage(label) {
    const context = await browser.newContext({viewport: {width: 390, height: 844}, hasTouch: true});
    const page = await context.newPage();
    await page.setContent(`<p id="turn">Your turn</p><button aria-label="${label}">Act</button>`);
    return page;
  }

  // A replay in a finished shell must not consume the one final-board
  // milestone. The banner remains visible even one move before the end.
  const history = await reviewerPage('Share match');
  await history.setContent(`
    <div data-testid="finished-match"><button>Share match</button><div data-testid="game-stage"></div></div>
    <button data-testid="history-previous">Previous move</button>
    <span data-testid="history-status">Move 8 of 9</span>
    <button data-testid="history-end">Go to end</button>`);
  const finalPosition = requirePaintedCount =>
    history.evaluate(liveFinishedPosition, {moves: 9, requirePaintedCount});
  assert.equal(await finalPosition(false), false);
  assert.equal(await finalPosition(true), false);
  await history.getByTestId('history-end').evaluate(node => node.remove());
  await history.getByTestId('history-status').evaluate(node => { node.textContent = 'Move 9 of 9'; });
  assert.equal(await finalPosition(false), false);
  await history.getByTestId('history-status').evaluate(node => node.remove());
  assert.equal(await finalPosition(false), true);
  assert.equal(await finalPosition(true), false);
  await history.getByTestId('history-previous').evaluate(node => node.remove());
  assert.equal(await finalPosition(false), false);
  const paint = count => history.getByTestId('game-stage').evaluate((node, value) => {
    node.setAttribute('data-painted-move-count', value);
  }, count);
  await paint('8');
  assert.equal(await finalPosition(true), false);
  await paint('9');
  assert.equal(await finalPosition(true), true);

  // Model a sync that is only recorded after the first visible result read.
  // Both samples of the first screenshot must already agree on the finish.
  const finishes = new Set(['other-match']);
  let reads = 0;
  const readFinish = verifiedFinishReader('pass_and_play', finishes, async page => {
    assert.equal(page, history);
    if (++reads === 1) setImmediate(() => finishes.add('local-match'));
    return 'local-match';
  });
  const localResult = await observePage(history, undefined, async () => ({
    finishedMatch: await readFinish(history),
  }));
  assert(localResult.synchronized);
  assert.equal(localResult.milestones.finishedMatch, 'local-match');
  assert.equal(reads, 3, 'Reconfirm the visible match after waiting, then sample again after capture');

  const missing = verifiedFinishReader('computer', finishes, () => 'missing-match');
  assert.equal(await missing(history), null, 'Another result cannot certify this board');
  setImmediate(() => finishes.add('missing-match'));
  assert.equal(await missing(history), null, 'The next sample must not start another wait');
  const online = verifiedFinishReader('multiplayer', finishes, () => 'online-match');
  setImmediate(() => finishes.add('online-match'));
  assert.equal(await online(history), null, 'Multiplayer must not wait for local sync');
  const changed = verifiedFinishReader('pass_and_play', finishes, () => {
    if (finishes.has('departed-match')) return 'other-match';
    setImmediate(() => finishes.add('departed-match'));
    return 'departed-match';
  });
  assert.equal(await changed(history), null, 'A different visible match invalidates the wait');
  await history.context().close();

  const first = await reviewerPage('Act as seat one');
  const second = await reviewerPage('Act as seat two');
  const capture = first.screenshot.bind(first);
  const milestones = () => first.evaluate(() => ({
    finishedMatch: document.querySelector('#turn').textContent === 'Match finished' ? 'synthetic-match' : null,
    walkthroughFinished: document.querySelector('#turn').textContent === 'Match finished',
  }));
  const observe = () => observePage(first, undefined, milestones);

  const initial = await observe();
  const other = await observePage(second);
  assert(initial.synchronized && other.synchronized);
  assert(initial.screenshot.equals(other.screenshot), 'Seat labels alone must not change the painted screenshot');
  assert.equal(initial.controls[0].label, 'Act as seat one');
  assert.equal(other.controls[0].label, 'Act as seat two');
  assert.equal((await observe()).controls[0].label, 'Act as seat one');

  // The first capture after a difficulty tap should bracket the mounted board.
  const picker = await reviewerPage('Placeholder');
  await picker.setContent(`<h2>Computer difficulty</h2>
    <button disabled>Easy</button><button id="choose">Medium</button><button>Hard</button>
    <button>Close dialog</button>
    <script>
      document.querySelector('#choose').onclick = () => {
        document.body.innerHTML = '<main data-testid="game-stage" style="height:300px" hidden>' +
          '<div role="progressbar" aria-label="Loading game board">Loading</div></main>';
        const stage = document.querySelector('main');
        setTimeout(() => {
          stage.hidden = false;
          setTimeout(() => {
            stage.innerHTML = '<button aria-label="Preparing turn">Board ready</button>' +
              '<span data-testid="history-status" aria-label="Current turn · Guest A" style="display:block;height:20px"></span>';
            // The stage and painted text stay fixed while the control changes.
            setTimeout(() => stage.firstChild.setAttribute('aria-label', 'Choose piece'), 180);
          }, 250);
        }, 50);
      };
    </script>`);
  const shown = await observePage(picker);
  const targets = computerDifficultyTargets(shown);
  assert.deepEqual(targets.map(control => control.label), ['Medium', 'Hard']);
  assert.deepEqual(computerDifficultyTargets({...shown, synchronized: false}), []);
  assert.deepEqual(computerDifficultyTargets({...shown, text: 'Your turn'}), []);
  assert.deepEqual(computerDifficultyTargets({...shown, controls: targets}), []);
  assert.deepEqual(computerDifficultyTargets({...shown, controls: [...shown.controls, targets[0]]}), []);
  const session = {page: picker, touch: true, difficultyTargets: targets};
  const [medium] = targets;
  await perform(session, {action: 'tap', x: medium.x + 3, y: medium.y});
  const takePicker = picker.screenshot.bind(picker);
  let openingCaptures = 0;
  picker.screenshot = options => {
    openingCaptures++;
    return takePicker(options);
  };
  const opening = await observeSession(session);
  assert.equal(openingCaptures, 1);
  assert.equal(opening.synchronized, true);
  assert.equal(opening.text, 'Board ready');
  assert.deepEqual(opening.controls.map(control => control.label), ['Choose piece']);
  assert.equal(session.waitForOpening, false);
  await perform(session, {action: 'tap', x: medium.x, y: medium.y});
  assert.equal(session.waitForOpening, false, 'A board tap cannot reuse picker geometry');

  // Play again can leave the old result visible, then hold the new board
  // on the computer's turn before unlocking the human controls.
  await picker.setContent(`<section data-testid="finished-match">
    <div data-testid="finished-board-actions">Play again</div>
    <main data-testid="game-stage" style="height:300px">Old board</main></section>
    <aside><h2>Computer difficulty</h2><button>Easy</button><button>Medium</button><button>Hard</button></aside>
    <script>
      document.querySelector('button').onclick = () => {
        document.querySelector('aside').remove();
        setTimeout(() => {
          document.body.innerHTML = '<span data-testid="history-status">Current turn · Computer 1</span>' +
            '<main data-testid="game-stage" style="height:300px">Opening</main>';
          setTimeout(() => {
            document.querySelector('span').textContent = 'Current turn · Guest A';
            document.querySelector('main').innerHTML = '<button>Choose piece</button>';
          }, 420);
        }, 320);
      };
    </script>`);
  session.difficultyTargets = computerDifficultyTargets(await observePage(picker));
  const [easy] = session.difficultyTargets;
  assert.equal(easy?.label, 'Easy');
  await perform(session, {action: 'tap', x: easy.x, y: easy.y});
  const rematch = await observeSession(session);
  assert(rematch.synchronized);
  assert.deepEqual(rematch.controls.map(control => control.label), ['Choose piece']);

  await picker.setContent('<h2>Computer difficulty</h2><button>Easy</button><button>Medium</button><button>Hard</button>');
  session.difficultyTargets = computerDifficultyTargets(await observePage(picker));
  const hard = session.difficultyTargets.find(control => control.label === 'Hard');
  await perform(session, {action: 'tap', x: hard.x, y: hard.y + hard.height});
  assert.equal(session.waitForOpening, false, 'A tap outside the button does not trigger a wait');
  session.difficultyTargets = computerDifficultyTargets(await observePage(picker));
  await perform(session, {action: 'tap', x: hard.x, y: hard.y});
  await perform(session, {action: 'key', key: 'Escape'});
  assert.equal(session.waitForOpening, false, 'An intervening gesture clears the wait');
  session.difficultyTargets = computerDifficultyTargets(await observePage(picker));
  await perform(session, {action: 'tap', x: hard.x, y: hard.y});
  assert.equal(session.waitForOpening, true);
  assert.match((await observeSession(session)).text, /Computer difficulty/,
    'If no board mounts, the next observation still shows the actual screen');
  assert.equal(session.waitForOpening, false);

  const reloaded = await reviewerPage('Placeholder');
  const reloadUrl = 'http://127.0.0.1/observation-reload';
  let reloadLabel = 'Original action';
  await reloaded.route(reloadUrl, route => route.fulfill({
    contentType: 'text/html',
    body: `<p>Your turn</p><button aria-label="${reloadLabel}">Act</button>`,
  }));
  await reloaded.goto(reloadUrl);
  const originalDocument = await observePage(reloaded);
  assert.equal(originalDocument.controls[0].label, 'Original action');
  reloadLabel = 'Action after reload';
  await reloaded.reload();
  const replacementDocument = await observePage(reloaded);
  assert(replacementDocument.screenshot.equals(originalDocument.screenshot));
  assert.equal(replacementDocument.synchronized, true);
  assert.equal(replacementDocument.controls[0].label, 'Action after reload');

  // Paint the old board, then deliberately advance the same page's DOM before
  // the post-screenshot sample. Keep that real old screenshot in the result.
  first.screenshot = async options => {
    const screenshot = await capture(options);
    await first.evaluate(() => {
      document.querySelector('#turn').textContent = 'Match finished';
      document.querySelector('button').setAttribute('aria-label', 'Review result');
    });
    return screenshot;
  };
  const transition = await observe();
  first.screenshot = capture;
  assert(transition.screenshot.equals(initial.screenshot));
  assert.equal(transition.text, '');
  assert.deepEqual(transition.controls, []);
  assert.equal(transition.synchronized, false);
  assert.equal(transition.milestones, null);
  assert.equal(transition.disputedFinishedMatch, 'synthetic-match');
  assert.equal(transition.disputedWalkthroughPage, null);

  let recheckCaptures = 0;
  first.screenshot = async options => {
    recheckCaptures++;
    return capture(options);
  };
  const verified = id => id === 'synthetic-match';
  assert.equal(await recheckTerminalObservation(first, transition, milestones, () => false), null);
  assert.equal(recheckCaptures, 0, 'A natural server result is required before recapturing');
  const otherMatch = async () => ({finishedMatch: 'another-match', walkthroughFinished: false});
  assert.equal(await recheckTerminalObservation(first, transition, otherMatch, verified), null);
  assert.equal(recheckCaptures, 1, 'Do not recapture again when the displayed match changes');
  const settled = await recheckTerminalObservation(first, transition, milestones, verified);
  assert.equal(recheckCaptures, 2, 'A verified disputed terminal frame gets one fresh bracket');
  first.screenshot = capture;
  assert(transition.screenshot.equals(initial.screenshot), 'The disputed frame remains unchanged');
  assert.equal(transition.synchronized, false);

  assert(!settled.screenshot.equals(initial.screenshot));
  assert.match(settled.text, /Match finished/);
  assert.equal(settled.controls[0].label, 'Review result');
  assert.deepEqual(settled.milestones, {finishedMatch: 'synthetic-match', walkthroughFinished: true});
  assert.deepEqual(await observe(), settled, 'Repeated stable observations must retain their metadata');

  // A stable pair of DOM reads can still be contradicted by stale paint. A
  // different accessible name produces exactly the same real JPEG.
  await first.locator('button').evaluate(button => button.setAttribute('aria-label', 'Different action'));
  const repeated = await observe();
  assert(repeated.screenshot.equals(settled.screenshot));
  assert.equal(repeated.text, settled.text);
  assert.deepEqual(repeated.controls, []);
  assert.equal(repeated.synchronized, false);
  assert.equal(repeated.milestones, null);
  assert.equal(await recheckTerminalObservation(first, repeated, milestones, verified), null,
    'An existing metadata conflict remains a gap when the recheck cannot corroborate it');
  assert.deepEqual(await observe(), repeated, 'Repeated conflicts must not become trusted');
  assert.equal((await observePage(second)).controls[0].label, 'Act as seat two');

  // Test the reverse mismatch independently: preserve valid control metadata
  // while the same pixels contradict newly sampled turn text.
  await first.locator('button').evaluate(button => button.setAttribute('aria-label', 'Review result'));
  await first.locator('#turn').evaluate(turn => { turn.textContent = 'Match finished in a draw'; });
  first.screenshot = async () => settled.screenshot;
  const stalePaint = await observePage(first, undefined, () => settled.milestones);
  first.screenshot = capture;
  assert.equal(stalePaint.synchronized, false);
  assert.equal(stalePaint.text, '');
  assert.deepEqual(stalePaint.controls, settled.controls);
  assert.equal(stalePaint.milestones, null);
  assert.match((await observe()).text, /Match finished in a draw/);
  const unbound = await reviewerPage('New board action');
  const captureUnbound = unbound.screenshot.bind(unbound);
  // The first retained pixels can already show the new board even though
  // the DOM changed while taking them. Keep the screenshot, and allow a
  // later agreeing bracket to corroborate those pixels for the first time.
  unbound.screenshot = async options => {
    await unbound.evaluate(() => {
      document.querySelector('#turn').textContent = 'New board ready';
      document.querySelector('button').setAttribute('aria-disabled', 'true');
    });
    return captureUnbound(options);
  };
  const firstReadyImage = await observePage(unbound);
  assert.equal(firstReadyImage.text, '');
  assert.deepEqual(firstReadyImage.controls, []);
  assert.equal(firstReadyImage.synchronized, false);
  unbound.screenshot = captureUnbound;
  const settledReadyImage = await observePage(unbound);
  assert(settledReadyImage.screenshot.equals(firstReadyImage.screenshot));
  assert.match(settledReadyImage.text, /New board ready/);
  assert.equal(settledReadyImage.controls[0].disabled, true);
  assert.equal(settledReadyImage.synchronized, true);

  // An invited participant can become active between sampling the waiting
  // label and capturing the image. Only that page may supply a fresh view.
  const invited = await reviewerPage('Waiting');
  await invited.setContent(`
    <main data-testid="game-stage">
      <p data-testid="history-status">Waiting for Player 1</p>
      <button disabled>Choose</button>
    </main>`);
  const turnMilestones = async () => ({
    activeTurn: await invited.evaluate(visibleTurnReady, {player: 'Player 2', activeOnly: true}) ? 2 : null,
  });
  const captureInvited = invited.screenshot.bind(invited);
  invited.screenshot = async options => {
    await invited.evaluate(() => {
      document.querySelector('p').textContent = 'Current turn · Player 2';
      document.querySelector('button').disabled = false;
    });
    return captureInvited(options);
  };
  const arrival = await observePage(invited, undefined, turnMilestones);
  assert.equal(arrival.synchronized, false);
  assert.equal(arrival.milestones, null);
  let turnCaptures = 0;
  invited.screenshot = options => {
    turnCaptures++;
    return captureInvited(options);
  };
  assert.equal(await recheckTurnObservation(invited, arrival, turnMilestones, 1), null);
  assert.equal(turnCaptures, 0);
  let foreignSamples = 0;
  assert.equal(await recheckTurnObservation(second, arrival, () => { foreignSamples++; }, 2), null);
  assert.equal(foreignSamples, 0);
  const readyTurn = await recheckTurnObservation(invited, arrival, turnMilestones, 2);
  assert.equal(turnCaptures, 1);
  assert(readyTurn?.synchronized);
  assert.equal(readyTurn.milestones.activeTurn, 2);
  assert.match(readyTurn.text, /Current turn · Player 2/);
  assert.equal(readyTurn.controls[0].disabled, false);
  assert.equal(await recheckTurnObservation(invited, readyTurn, turnMilestones, 2), null);
  assert.equal(turnCaptures, 1);
  await invited.locator('p').evaluate(node => { node.textContent = 'Waiting for Player 3'; });
  assert.equal(await recheckTurnObservation(invited, arrival, turnMilestones, 2), null);
  // A live update can also arrive immediately after the outer DOM read,
  // before the host has even requested the screenshot.
  await invited.locator('button').evaluate(node => { node.disabled = true; });
  const main = invited.mainFrame();
  const evaluate = main.evaluate.bind(main);
  main.evaluate = async (probe, arg) => {
    const value = await evaluate(probe, arg);
    if (probe === visibleFrame) {
      main.evaluate = evaluate;
      await evaluate(() => {
        document.querySelector('p').textContent = 'Current turn · Player 2';
        document.querySelector('button').disabled = false;
      });
    }
    return value;
  };
  const earlyArrival = await observeSession({page: invited}, turnMilestones);
  assert.equal(earlyArrival.synchronized, false);
  const earlyReady = await recheckTurnObservation(invited, earlyArrival, turnMilestones, 2);
  assert(earlyReady?.synchronized);
  assert.match(earlyReady.text, /Current turn · Player 2/);
  assert.equal(earlyReady.controls[0].disabled, false);
  await invited.setContent('<button data-testid="finished-board-actions">Review</button>');
  assert.equal(await invited.evaluate(visibleTurnReady, 'Player 2'), true);
  assert.equal(await invited.evaluate(visibleTurnReady, {player: 'Player 2', activeOnly: true}), false);
  await invited.context().close();

  // The real last-step footer can be visible while the board is still
  // settling. Use a generic walkthrough shell with the same outer controls.
  const walkthrough = await reviewerPage('Initial action');
  const walkthroughMarkup = `<style>body { min-height: 1300px; }</style>
  <div id="walkthrough-spacer"></div>
  <main data-testid="walkthrough">
    <div data-testid="walkthrough-stage">Walkthrough board</div>
    <p data-testid="walkthrough-text">Waiting for the board</p>
    <button data-testid="walkthrough-exit-end">Exit walkthrough</button>
    <button data-testid="walkthrough-begin-play" disabled>Begin play</button>
  </main>`;
  await walkthrough.setContent(walkthroughMarkup);
  const takeWalkthrough = walkthrough.screenshot.bind(walkthrough);
  const readWalkthrough = async () => {
    const walkthroughEnd = await walkthrough.evaluate(visibleWalkthroughEnd);
    return {finishedMatch: null, walkthroughFinished: walkthroughEnd.complete, walkthroughEnd};
  };
  const ready = () => walkthrough.evaluate(() => {
    document.querySelector('[data-testid="walkthrough-text"]').textContent = 'Match finished';
    document.querySelector('[data-testid="walkthrough-begin-play"]').disabled = false;
  });
  const measureLayout = () => walkthrough.evaluate(() => ({
    pageTop: visualViewport.pageTop,
    viewport: [visualViewport.width, visualViewport.height],
    footerTop: document.querySelector('[data-testid="walkthrough-exit-end"]').getBoundingClientRect().top,
  }));
  assert.deepEqual((await readWalkthrough()).walkthroughEnd, {atEnd: true, complete: false});
  const initialLayout = await measureLayout();
  walkthrough.screenshot = async options => {
    await ready();
    await walkthrough.evaluate(() => {
      document.getElementById('walkthrough-spacer').style.height = '100px';
      window.scrollTo(0, 30);
    });
    return takeWalkthrough(options);
  };
  const disputedWalkthrough = await observePage(walkthrough, undefined, readWalkthrough);
  const shiftedLayout = await measureLayout();
  assert.notEqual(shiftedLayout.pageTop, initialLayout.pageTop, 'The first bracket spans a measured scroll change');
  assert.notEqual(shiftedLayout.footerTop, initialLayout.footerTop, 'The final controls reflow in the first bracket');
  assert.deepEqual(shiftedLayout.viewport, initialLayout.viewport);
  const originalWalkthroughPixels = Buffer.from(disputedWalkthrough.screenshot);
  assert.equal(disputedWalkthrough.synchronized, false);
  assert.equal(disputedWalkthrough.milestones, null);
  assert.equal(disputedWalkthrough.disputedFinishedMatch, null);
  assert(disputedWalkthrough.disputedWalkthroughPage);

  let walkthroughCaptures = 0;
  walkthrough.screenshot = async options => {
    walkthroughCaptures++;
    return takeWalkthrough(options);
  };
  let otherSeatSamples = 0;
  assert.equal(await recheckWalkthroughObservation(second, disputedWalkthrough, () => { otherSeatSamples++; }), null,
    'A disputed image is bound to its own page and fixed seat');
  assert.equal(otherSeatSamples, 0);
  assert.equal(walkthroughCaptures, 0);
  const recoveredWalkthrough = await recheckWalkthroughObservation(walkthrough, disputedWalkthrough, readWalkthrough);
  assert.equal(walkthroughCaptures, 1, 'One fresh bracket corroborates the final walkthrough');
  assert.deepEqual(await measureLayout(), shiftedLayout, 'The fresh bracket keeps its settled layout');
  assert.equal(recoveredWalkthrough.synchronized, true);
  assert.equal(recoveredWalkthrough.milestones.walkthroughFinished, true);
  assert(recoveredWalkthrough.screenshot.equals(originalWalkthroughPixels));
  assert(disputedWalkthrough.screenshot.equals(originalWalkthroughPixels));
  assert.equal(disputedWalkthrough.milestones, null, 'Do not attach the new evidence to the old frame');
  await checkFrameEvidence(disputedWalkthrough, recoveredWalkthrough, settled);

  await walkthrough.getByTestId('walkthrough-text').evaluate(node => { node.hidden = true; });
  assert.deepEqual((await readWalkthrough()).walkthroughEnd, {atEnd: true, complete: false});
  assert.equal(await recheckWalkthroughObservation(walkthrough, disputedWalkthrough, readWalkthrough), null,
    'The final footer alone does not prove the walkthrough is finished');
  assert.equal(walkthroughCaptures, 2);
  await walkthrough.getByTestId('walkthrough-text').evaluate(node => { node.hidden = false; });
  await walkthrough.getByTestId('walkthrough-begin-play').evaluate(node => {
    node.style.position = 'absolute';
    node.style.top = '1000px';
  });
  assert.deepEqual((await readWalkthrough()).walkthroughEnd, {atEnd: true, complete: false});
  assert.equal(await recheckWalkthroughObservation(walkthrough, disputedWalkthrough, readWalkthrough), null,
    'Off-screen completion controls cannot corroborate the captured board');
  assert.equal(walkthroughCaptures, 3);
  await walkthrough.getByTestId('walkthrough-begin-play').evaluate(node => {
    node.style.position = '';
    node.style.top = '';
  });

  let allowScreenshot;
  walkthrough.screenshot = () => {
    walkthroughCaptures++;
    return new Promise(resolve => { allowScreenshot = resolve; });
  };
  assert.equal(await recheckWalkthroughObservation(walkthrough, disputedWalkthrough, readWalkthrough), null,
    'A timed-out recheck keeps the original observation');
  assert.equal(walkthroughCaptures, 4);
  allowScreenshot(originalWalkthroughPixels);

  walkthrough.screenshot = async options => {
    const pixels = await takeWalkthrough(options);
    await walkthrough.evaluate(() => window.scrollTo(0, 50));
    return pixels;
  };
  assert.equal(await recheckWalkthroughObservation(walkthrough, disputedWalkthrough, readWalkthrough), null,
    'A layout change inside the fresh bracket still prevents binding');
  walkthrough.screenshot = takeWalkthrough;

  await walkthrough.reload();
  await walkthrough.setContent(walkthroughMarkup);
  await ready();
  await walkthrough.evaluate(() => window.scrollTo(0, 0));
  assert.deepEqual((await readWalkthrough()).walkthroughEnd, {atEnd: true, complete: true});
  assert.equal(await recheckWalkthroughObservation(walkthrough, disputedWalkthrough, readWalkthrough), null,
    'A different document is ineligible even at the original URL with a finished walkthrough');
  await walkthrough.goto('about:blank#different-game');
  assert.equal(await recheckWalkthroughObservation(walkthrough, disputedWalkthrough, readWalkthrough), null,
    'A different route is ineligible');

  await walkthrough.setContent(walkthroughMarkup.replace(
    '<p data-testid="walkthrough-text">Waiting for the board</p>',
    '<p data-testid="walkthrough-position"></p>',
  ));
  const progress = walkthrough.getByTestId('walkthrough-position');
  const begin = walkthrough.getByTestId('walkthrough-begin-play');
  await progress.evaluate(node => { node.textContent = 'Step 7 of 7'; });
  assert.equal((await readWalkthrough()).walkthroughEnd.complete, false, 'A pending Begin play cannot prove completion');
  await begin.evaluate(node => { node.disabled = false; });
  const captionless = await observePage(walkthrough, undefined, readWalkthrough);
  assert.equal(captionless.synchronized, true);
  assert.deepEqual(captionless.milestones.walkthroughEnd, {atEnd: true, complete: true, lastStep: 7});

  await progress.evaluate(node => { node.textContent = 'Step 6 of 7'; });
  assert.equal((await readWalkthrough()).walkthroughEnd.complete, false, 'A nonfinal position is not completion');
  await progress.evaluate(node => {
    node.textContent = 'Step 7 of 7';
    node.hidden = true;
  });
  assert.equal((await readWalkthrough()).walkthroughEnd.complete, false, 'Hidden progress cannot certify completion');
  await progress.evaluate(node => {
    node.hidden = false;
    node.style.position = 'absolute';
    node.style.top = '1000px';
  });
  assert.equal((await readWalkthrough()).walkthroughEnd.complete, false, 'Off-screen progress cannot certify completion');
  await progress.evaluate(node => {
    node.style.position = '';
    node.style.top = '';
  });
  const walkthroughRoot = walkthrough.getByTestId('walkthrough');
  await walkthroughRoot.evaluate(node => { node.setAttribute('aria-busy', 'true'); });
  assert.equal((await readWalkthrough()).walkthroughEnd.complete, false, 'A busy transition cannot certify completion');
  await walkthroughRoot.evaluate(node => { node.removeAttribute('aria-busy'); });

  await begin.evaluate(node => { node.disabled = true; });
  walkthrough.screenshot = async options => {
    await begin.evaluate(node => { node.disabled = false; });
    return takeWalkthrough(options);
  };
  const disputedCaptionless = await observePage(walkthrough, undefined, readWalkthrough);
  assert.equal(disputedCaptionless.synchronized, false);
  assert(disputedCaptionless.disputedWalkthroughPage);
  walkthrough.screenshot = takeWalkthrough;
  const recoveredCaptionless = await recheckWalkthroughObservation(walkthrough, disputedCaptionless, readWalkthrough);
  assert.deepEqual(recoveredCaptionless?.milestones.walkthroughEnd, {atEnd: true, complete: true, lastStep: 7});
  assert.equal(disputedCaptionless.milestones, null);
} finally {
  await browser.close();
}
