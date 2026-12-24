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
  return {text: lines.join('\n').slice(0, 6000), controls};
}

export async function observePage(page) {
  const {width, height} = page.viewportSize();
  const frames = [await page.evaluate(visibleFrame, {offsetX: 0, offsetY: 0, width, height})];
  // Old compatibility games can render in a Portal-controlled iframe. Prefer
  // the parent screenshot, and extract child accessibility only from that
  // visible game frame, in top-level CSS coordinates.
  const gameFrames = '[data-testid="game-stage"] iframe,[data-testid="walkthrough-stage"] iframe';
  for (const element of await page.locator(gameFrames).elementHandles()) {
    try {
      const bounds = await element.boundingBox();
      if (!bounds || !await element.evaluate(node => {
        const {x, y, width, height} = node.getBoundingClientRect();
        return document.elementFromPoint(x + width / 2, y + height / 2) === node;
      })) continue;
      const frame = await element.contentFrame();
      if (frame && !frame.isDetached()) {
        frames.push(await frame.evaluate(visibleFrame, {offsetX: bounds.x, offsetY: bounds.y, width, height}));
      }
    } catch (error) {
      // The Portal can replace its compatibility frame while a guided
      // walkthrough is mounting. Keep the top-level screenshot and read the
      // new compatibility frame on the next observation.
      if (!/detached|execution context was destroyed/i.test(error.message)) throw error;
    } finally {
      await element.dispose().catch(() => {});
    }
  }
  const screenshot = await page.screenshot({type: 'jpeg', scale: 'css', quality: 76, timeout: 10000});
  if (screenshot.length > 1_000_000) throw new Error('Screenshot exceeds the observation limit');
  return {
    width, height, screenshot,
    text: frames.map(frame => frame.text).filter(Boolean).join('\n').slice(0, 6000),
    controls: frames.flatMap(frame => frame.controls).slice(0, 100),
  };
}
