import {setTimeout as delay} from 'node:timers/promises';
import {isDeepStrictEqual} from 'node:util';

// Every reviewer is pinned to a distinct Playwright page. Keep the most
// recent corroborated metadata for repeated pixels private to that page.
const previousFrames = new WeakMap();
const pendingTurnRechecks = new WeakSet();
const replacedFrame = error => /detached|execution context was destroyed/i.test(error.message);

// Participants join in account order, but the board can assign any seat.
// Keep these names distinct from the game's positional "Player 1" labels.
// The disposable checkpoint store restores the same names by account order.
export function participantName(participant) {
  if (!Number.isInteger(participant) || participant < 1 || participant > 10) throw new RangeError('Unknown participant');
  return 'Guest ' + 'ABCDEFGHIJ'[participant - 1];
}

export function visibleTurnReady(target) {
  const {player, activeOnly} = typeof target === 'string' ? {player: target} : target;
  function visible(node, opacityProperty = true) {
    if (!node || !node.checkVisibility({opacityProperty, visibilityProperty: true})) return false;
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && rect.right > 0 && rect.bottom > 0
      && rect.left < innerWidth && rect.top < innerHeight;
  }
  // Portal mounts its modal over the board before it fades in or receives
  // the dialog role. A transparent modal can still intercept input.
  if (Array.from(document.querySelectorAll('[aria-modal="true"]')).some(node => visible(node, false))) return false;
  // Waiting reviewers can wake for a result, but a result is never a live turn.
  if (visible(document.querySelector('[data-testid="finished-board-actions"]'))) return !activeOnly;
  const stage = document.querySelector('[data-testid="game-stage"]');
  const status = document.querySelector('[data-testid="history-status"]');
  const pending = document.querySelector('[data-testid="board-input-pending"]');
  const sending = stage?.querySelector('[data-testid="sending-move"]');
  if (!visible(stage) || !visible(status) || visible(pending) || visible(sending)) return false;
  if (activeOnly && (stage.closest('[data-testid="finished-match"]') ||
      visible(stage.querySelector('[aria-label="Loading game board"]')))) return false;
  // A move hint keeps the live turn label but locks the board until dismissed.
  if (stage.querySelector(':scope > [inert]')) return false;
  // Compact Portal layouts can abbreviate the painted turn label.
  const label = (status.getAttribute('aria-label') || status.textContent).trim().replace(/\s+/g, ' ');
  const prefix = 'Current turn · ';
  return label.startsWith(prefix) && label.slice(prefix.length).split(',').some(name => name.trim() === player);
}

function viewportLayout(point) {
  const viewport = window.visualViewport;
  const scroll = new Set([document.scrollingElement]);
  for (const {x, y} of [point, {x: innerWidth / 2, y: innerHeight / 2}]) {
    for (let node = document.elementFromPoint(x, y); node; node = node.parentElement) {
      if (node.scrollHeight > node.clientHeight || node.scrollWidth > node.clientWidth) scroll.add(node);
    }
  }
  const controls = [];
  for (const node of document.querySelectorAll('button,[role="button"],[role="link"],a[href],input,select,summary,iframe')) {
    const {left, right, top, bottom} = node.getBoundingClientRect();
    if (right <= 0 || bottom <= 0 || left >= innerWidth || top >= innerHeight || left === right || top === bottom) continue;
    controls.push([left, top, right, bottom].map(value => Math.round(value * 4)));
    if (controls.length === 100) break;
  }
  // This geometry sample stays in the operator process. It is never included
  // in an observation or used to retarget a physical action.
  return JSON.stringify([
    viewport?.pageLeft, viewport?.pageTop, viewport?.width, viewport?.height,
    [...scroll].map(node => [node?.scrollLeft, node?.scrollTop]), controls,
  ]);
}

export async function waitForScrollLayout(page, point) {
  const deadline = performance.now() + 1500;
  let previous;
  let stableSince = performance.now();
  while (performance.now() < deadline) {
    const sample = await page.evaluate(viewportLayout, point);
    const now = performance.now();
    if (sample !== previous) stableSince = now;
    else if (now - stableSince >= 100) return sample;
    previous = sample;
    await delay(25);
  }
  throw new Error('Mobile scroll layout did not settle');
}

// Give the Portal a chance to mount and paint the board before sampling.
// This is only a timing hint. The normal screenshot bracket decides trust.
export async function waitForComputerStage(page) {
  const timeout = 1000;
  const until = performance.now() + timeout;
  const paint = page.evaluate(async timeout => {
    function visibleBounds(stage) {
      if (!stage?.checkVisibility({opacityProperty: true, visibilityProperty: true})) return null;
      // Play again dismisses the picker before replacing the finished board.
      if (stage.closest('[data-testid="finished-match"]')) return null;
      // The stage can keep its final size while the canvas is still loading.
      const spinner = stage.querySelector('[aria-label="Loading game board"]');
      if (spinner?.checkVisibility({opacityProperty: true, visibilityProperty: true})) return null;
      const rect = stage.getBoundingClientRect();
      const left = Math.max(0, rect.left), right = Math.min(innerWidth, rect.right);
      const top = Math.max(0, rect.top), bottom = Math.min(innerHeight, rect.bottom);
      if (right <= left || bottom <= top ||
          !stage.contains(document.elementFromPoint((left + right) / 2, (top + bottom) / 2))) return null;
      return JSON.stringify([left, top, right, bottom]);
    }
    const deadline = performance.now() + timeout;
    let previousStage, previousBounds, stableSince;
    while (performance.now() < deadline) {
      const stage = document.querySelector('[data-testid="game-stage"]');
      const bounds = visibleBounds(stage);
      if (stage !== previousStage || bounds !== previousBounds) stableSince = performance.now();
      else if (bounds && performance.now() - stableSince >= 100) return true;
      previousStage = stage;
      previousBounds = bounds;
      await new Promise(resolve => requestAnimationFrame(resolve));
    }
  }, timeout).catch(() => {});
  // A mounted stage can retain its bounds as the opening controls replace
  // the loading UI. Check the visible projection within the same deadline.
  // These samples never bind metadata or replace the first screenshot.
  async function settle() {
    if (!await paint) return;
    const {width, height} = page.viewportSize();
    const human = {player: participantName(1), activeOnly: true};
    let previous, unchangedSince;
    while (performance.now() < until) {
      // The turn label and input lock can change without moving any controls.
      // Count only stable samples from the human turn, never time spent on a
      // computer animation, a loading board or the previous match's result.
      if (await page.evaluate(visibleTurnReady, human)) {
        if (performance.now() >= until) return;
        const current = await page.evaluate(visibleFrame, {offsetX: 0, offsetY: 0, width, height});
        const now = performance.now();
        if (!isDeepStrictEqual(current, previous)) unchangedSince = now;
        previous = current;
        if (now - unchangedSince >= 150 && now < until) {
          if (await page.evaluate(visibleTurnReady, human)) return;
          previous = undefined;
        }
      } else {
        previous = undefined;
      }
      await delay(50);
    }
  }
  // A paused or replaced page still gets the regular observation.
  await Promise.race([settle().catch(() => {}), delay(timeout, undefined, {ref: false})]);
}

// This function runs unchanged in the presented frame. It reads only text and
// controls painted inside the viewport, without exporting DOM or attributes.
export function visibleFrame({offsetX, offsetY, width, height}) {
  const box = rect => {
    const left = Math.max(rect.left, 0, -offsetX);
    const top = Math.max(rect.top, 0, -offsetY);
    const right = Math.min(rect.right, innerWidth, width - offsetX);
    const bottom = Math.min(rect.bottom, innerHeight, height - offsetY);
    if (right <= left || bottom <= top) return null;
    return {left, top, right, bottom};
  };
  const revealed = element => {
    if (!element || element.closest('script,style,template,[hidden],[aria-hidden="true"]')) return false;
    return element.checkVisibility({opacityProperty: true, visibilityProperty: true});
  };
  const visiblePoint = (element, bounds) => {
    for (const [dx, dy] of [[.5, .5], [.25, .5], [.75, .5], [.5, .25], [.5, .75]]) {
      const x = bounds.left + (bounds.right - bounds.left) * dx;
      const y = bounds.top + (bounds.bottom - bounds.top) * dy;
      const painted = document.elementFromPoint(x, y);
      if (painted && (element.contains(painted) || painted.contains(element))) {
        return {x: Math.floor(x + offsetX), y: Math.floor(y + offsetY)};
      }
    }
    return null;
  };
  const cleaned = value => typeof value === 'string' ? value.replace(/\s+/g, ' ').trim() : '';
  const controls = [];
  for (const element of document.querySelectorAll(
    'button,[role="button"],[role="link"],a[href],[role="slider"],input[type="range"],select,summary',
  )) {
    if (controls.length >= 100) break;
    if (!revealed(element)) continue;
    const bounds = box(element.getBoundingClientRect());
    const point = bounds && visiblePoint(element, bounds);
    if (!point) continue;
    const references = element.getAttribute('aria-labelledby')?.split(/\s+/).flatMap(id => {
      const node = document.getElementById(id);
      const bounds = node && box(node.getBoundingClientRect());
      return revealed(node) && bounds && visiblePoint(node, bounds) ? [node.textContent] : [];
    });
    const label = cleaned(references?.join(' ') || element.getAttribute('aria-label') ||
      element.innerText || (element instanceof SVGElement && element.querySelector('title')?.textContent));
    if (!label) continue;
    controls.push({
      ...point, role: element.getAttribute('role') || element.localName,
      label: label.slice(0, 240),
      width: Math.round(bounds.right - bounds.left),
      height: Math.round(bounds.bottom - bounds.top),
      disabled: Boolean(element.closest(':disabled,[aria-disabled="true"],[inert]')),
    });
  }

  const lines = [];
  let characters = 0;
  const walker = document.createTreeWalker(document.body ?? document.documentElement, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node && characters < 6000; node = walker.nextNode()) {
    const line = cleaned(node.textContent);
    const parent = node.parentElement;
    if (!line || parent?.closest('title,desc') || !revealed(parent)) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    // Test the visible portion of each line. Words below a scroll clip or
    // under a dialog cannot be read through this interface.
    for (const rect of range.getClientRects()) {
      const bounds = box(rect);
      if (!bounds || !visiblePoint(parent, bounds)) continue;
      // A text node can span several lines. Choose only glyphs in the
      // painted rectangle, so a clipped continuation stays private.
      const shown = [];
      for (let index = 0; index < Math.min(node.length, 2000); index++) {
        range.setStart(node, index);
        range.setEnd(node, index + 1);
        const glyph = range.getBoundingClientRect();
        if (glyph.top >= rect.bottom || glyph.bottom <= rect.top) continue;
        if (glyph.right > bounds.left && glyph.left < bounds.right) {
          const hit = box(glyph);
          if (hit && visiblePoint(parent, hit)) shown.push(node.textContent[index]);
        }
      }
      const rendered = cleaned(shown.join(''));
      if (rendered) {
        lines.push(rendered);
        characters += rendered.length + 1;
      }
      if (characters >= 6000) break;
      range.selectNodeContents(node);
    }
  }
  const viewport = window.visualViewport;
  const layout = [viewport?.pageLeft, viewport?.pageTop, viewport?.width, viewport?.height];
  return {text: lines.join('\n').slice(0, 6000), controls, documentEpoch: performance.timeOrigin, layout};
}

// Read only the outer Portal walkthrough. The last-step footer can appear
// before the renderer settles, so it can trigger a recheck but cannot prove it.
export function visibleWalkthroughEnd() {
  const walkthrough = document.querySelector('[data-testid="walkthrough"]');
  function visible(node, unobscured = true) {
    if (!node || node.closest('[hidden],[aria-hidden="true"]') ||
        !node.checkVisibility({opacityProperty: true, visibilityProperty: true})) return false;
    const bounds = node.getBoundingClientRect();
    const left = Math.max(0, bounds.left), right = Math.min(innerWidth, bounds.right);
    const top = Math.max(0, bounds.top), bottom = Math.min(innerHeight, bounds.bottom);
    if (right <= left || bottom <= top) return false;
    if (!unobscured) return true;
    const painted = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
    return Boolean(painted && node.contains(painted));
  }
  const stage = walkthrough?.querySelector('[data-testid="walkthrough-stage"]');
  const exit = walkthrough?.querySelector('[data-testid="walkthrough-exit-end"]');
  const begin = walkthrough?.querySelector('[data-testid="walkthrough-begin-play"]');
  const caption = walkthrough?.querySelector('[data-testid="walkthrough-text"]');
  const atEnd = visible(stage, false) && visible(exit);
  const unavailable = ':disabled,[aria-disabled="true"],[inert]';
  if (!atEnd || !visible(begin) || begin.closest(unavailable)) return {atEnd, complete: false};
  if (visible(caption) && caption.textContent === 'Match finished') return {atEnd, complete: true};

  // The audit browser uses en-US. The Portal only shows this outer progress
  // after the current move paints, and enables Begin play once seeking ends.
  const position = walkthrough.querySelector('[data-testid="walkthrough-position"]');
  const lastStep = visible(position) && /^Step ([1-9]\d*) of \1$/.exec(position.textContent.trim());
  if (!lastStep || exit.closest(unavailable) ||
      [stage, position, begin, exit].some(node => node.closest('[aria-busy="true"],[inert]'))) {
    return {atEnd, complete: false};
  }
  return {atEnd, complete: true, lastStep: Number(lastStep[1])};
}

async function samplePage(page, width, height, readMilestones, beforeScreenshot) {
  try {
    const route = page.url();
    const main = page.mainFrame();
    const frames = [];
    async function sample(frame, offsetX, offsetY, box) {
      const url = frame.url();
      const visible = await frame.evaluate(visibleFrame, {offsetX, offsetY, width, height});
      if (frame.isDetached() || frame.url() !== url) return false;
      const {documentEpoch, layout, text, controls} = visible;
      frames.push({frame, position: {url, box, documentEpoch, layout}, text, controls});
      return true;
    }
    // Bracket the visible metadata too. A live update can arrive after we
    // read the waiting label but before we finish sampling the game frames.
    let milestones;
    if (beforeScreenshot) milestones = await readMilestones();
    if (!await sample(main, 0, 0, null)) return null;
    // Compatibility games can render in a Portal-controlled iframe. Keep
    // extraction inside its visible bounds in top-level CSS coordinates.
    const gameFrames = '[data-testid="game-stage"] iframe,[data-testid="walkthrough-stage"] iframe';
    const elements = await page.locator(gameFrames).elementHandles();
    try {
      for (const element of elements) {
        const bounds = await element.boundingBox();
        if (!bounds || !await element.evaluate(node => {
          const {x, y, width, height} = node.getBoundingClientRect();
          return document.elementFromPoint(x + width / 2, y + height / 2) === node;
        })) continue;
        const frame = await element.contentFrame();
        if (!frame || frame.isDetached() || !await sample(frame, bounds.x, bounds.y, bounds)) return null;
      }
    } finally {
      await Promise.all(elements.map(element => element.dispose().catch(() => {})));
    }
    if (!beforeScreenshot) milestones = await readMilestones();
    const viewport = page.viewportSize();
    if (page.url() !== route || viewport.width !== width || viewport.height !== height) return null;
    return {
      frames: frames.map(({frame}) => frame),
      position: {route, frames: frames.map(({position}) => position), milestones},
      text: frames.map(frame => frame.text).filter(Boolean).join('\n').slice(0, 6000),
      controls: frames.flatMap(frame => frame.controls).slice(0, 100),
    };
  } catch (error) {
    // A replaced compatibility frame invalidates metadata, not the pixels
    // already captured from its parent page.
    if (!replacedFrame(error)) throw error;
    return null;
  }
}

async function capturePage(page, readMilestones) {
  const {width, height} = page.viewportSize();
  const before = await samplePage(page, width, height, readMilestones, true);
  const screenshot = await page.screenshot({type: 'jpeg', scale: 'css', quality: 76, timeout: 10000});
  if (screenshot.length > 1_000_000) throw new Error('Screenshot exceeds the observation limit');
  const after = await samplePage(page, width, height, readMilestones, false);
  return {width, height, screenshot, before, after};
}

function samePosition(first, second) {
  return first.frames.length === second.frames.length && first.frames.every((frame, index) => frame === second.frames[index]) &&
    isDeepStrictEqual(first.position, second.position);
}

function mainPageIdentity(sample) {
  if (!sample) return null;
  const {url, documentEpoch, layout} = sample.position.frames[0];
  const [, , viewportWidth, viewportHeight] = layout;
  return {frame: sample.frames[0], route: sample.position.route, url, documentEpoch, viewportWidth, viewportHeight};
}

function sameMainPage(first, second) {
  return first && second && first.frame === second.frame && first.route === second.route &&
    first.url === second.url && first.documentEpoch === second.documentEpoch &&
    first.viewportWidth === second.viewportWidth && first.viewportHeight === second.viewportHeight;
}

function liveTurn(sample) {
  const milestones = sample?.position.milestones;
  if (milestones?.finishedMatch || milestones?.walkthroughFinished || milestones?.walkthroughEnd?.atEnd) return;
  return milestones?.activeTurn;
}

function bindMetadata(page, {width, height, screenshot, before, after}) {
  const preceding = previousFrames.get(page);
  const stable = before && after && samePosition(before, after);
  // A reload can paint identical pixels while replacing the document and
  // its controls. A stable capture of the new document starts a new binding.
  const newDocument = stable && preceding?.sample &&
    preceding.sample.position.frames[0].documentEpoch !== after.position.frames[0].documentEpoch;
  const prior = !newDocument && preceding?.screenshot.equals(screenshot) ? preceding : {screenshot};
  const sameFrame = stable && (!prior.sample || samePosition(prior.sample, after));
  function corroborate(key) {
    const seen = prior[key];
    const matches = Boolean(sameFrame && isDeepStrictEqual(before[key], after[key]) &&
      (seen === undefined || isDeepStrictEqual(seen, after[key])));
    // Leave a disputed first capture unbound. A subsequent stable bracket
    // can corroborate it, but cannot replace an earlier corroborated value
    // while the pixels stay the same.
    if (matches) prior[key] = after[key];
    return matches;
  }
  const textMatches = corroborate('text');
  const controlsMatch = corroborate('controls');
  const synchronized = textMatches && controlsMatch;
  if (sameFrame && !prior.sample && (textMatches || controlsMatch)) {
    prior.sample = {frames: after.frames, position: after.position};
  }
  previousFrames.set(page, prior);
  // The initial paint may reflow or scroll within the same document. Only
  // the fresh bracket must agree on layout before it can bind metadata.
  const current = !synchronized && mainPageIdentity(after);
  const recoveryPage = current && sameMainPage(mainPageIdentity(before), current) ? current : null;
  const participant = liveTurn(after);
  return {
    width, height, screenshot, synchronized,
    text: textMatches ? after.text : '',
    controls: controlsMatch ? after.controls : [],
    milestones: synchronized ? after.position.milestones : null,
    disputedFinishedMatch: synchronized ? null : after?.position.milestones?.finishedMatch ?? null,
    disputedWalkthroughPage: after?.position.milestones?.walkthroughEnd?.atEnd ? recoveryPage : null,
    // Only a sampled transition from unavailable to this page's own turn
    // qualifies. Missing samples and ordinary metadata disputes do not.
    disputedTurnPage: recoveryPage && liveTurn(before) === null && participant
      ? {...recoveryPage, participant} : null,
  };
}

export async function observePage(page, scrollPoint, readMilestones = () => null) {
  if (!scrollPoint) return bindMetadata(page, await capturePage(page, readMilestones));
  for (let attempt = 0; attempt < 2; attempt++) {
    const before = await waitForScrollLayout(page, scrollPoint);
    const observation = await capturePage(page, readMilestones);
    if (before === await page.evaluate(viewportLayout, scrollPoint)) return bindMetadata(page, observation);
  }
  throw new Error('Mobile scroll layout changed during observation');
}

async function captureRecheck(page, readMilestones, pending) {
  // A slow additional capture must not delay delivery of the original frame
  // or update its metadata after the reviewer receives it.
  if (pending?.has(page)) return null;
  pending?.add(page);
  const cancelTimeout = new AbortController();
  try {
    return await Promise.race([
      // The timeout only ends the wait. Keep this page busy until the
      // underlying screenshot and its metadata samples actually settle.
      capturePage(page, readMilestones).finally(() => pending?.delete(page)),
      delay(600, null, {signal: cancelTimeout.signal}),
    ]);
  } catch {
    return null;
  } finally {
    cancelTimeout.abort();
  }
}

export async function recheckTerminalObservation(page, initial, readMilestones, verifiedFinish) {
  const match = initial.disputedFinishedMatch;
  if (!match || !verifiedFinish(match)) return null;
  const capture = await captureRecheck(page, readMilestones);
  if (!capture || capture.before?.position.milestones?.finishedMatch !== match ||
      capture.after?.position.milestones?.finishedMatch !== match) return null;
  const checked = bindMetadata(page, capture);
  return checked.milestones?.finishedMatch === match ? checked : null;
}

async function recheckSamePage(page, initial, readMilestones, original, ready, pending) {
  if (!original || page.mainFrame() !== original.frame || page.url() !== original.route) return null;
  const capture = await captureRecheck(page, readMilestones, pending);
  if (!capture || capture.width !== initial.width || capture.height !== initial.height ||
      ![capture.before, capture.after].every(sample => sameMainPage(original, mainPageIdentity(sample)) && ready(sample))) {
    return null;
  }
  const checked = bindMetadata(page, capture);
  return checked.synchronized ? checked : null;
}

export async function recheckWalkthroughObservation(page, initial, readMilestones) {
  return recheckSamePage(page, initial, readMilestones, initial.disputedWalkthroughPage, sample =>
    sample.position.milestones?.walkthroughFinished && sample.position.milestones.walkthroughEnd?.complete);
}

export async function recheckTurnObservation(page, initial, readMilestones, participant) {
  const original = initial.disputedTurnPage;
  if (!original || original.participant !== participant) return null;
  return recheckSamePage(page, initial, readMilestones, original,
    sample => liveTurn(sample) === participant, pendingTurnRechecks);
}
