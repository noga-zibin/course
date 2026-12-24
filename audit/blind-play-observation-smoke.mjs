// Deterministic real-browser capture boundaries for the trusted observation host.
import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {observePage, recheckTerminalObservation} from './blind-play-observation.mjs';

const browser = await chromium.launch({args: ['--no-sandbox']});
try {
  async function reviewerPage(label) {
    const context = await browser.newContext({viewport: {width: 390, height: 844}, hasTouch: true});
    const page = await context.newPage();
    await page.setContent(`<p id="turn">Your turn</p><button aria-label="${label}">Act</button>`);
    return page;
  }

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
} finally {
  await browser.close();
}
