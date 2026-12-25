// Only the trusted compatibility host and precomputed scenes run in this browser.
// No game source, user sessions, API calls or network resources are needed.
const {chromium} = require('playwright');
const fs = require('node:fs');
const path = require('node:path');

async function render(browser, app, {document, scenes, sizes, cover}) {
  const page = await browser.newPage({hasTouch:true, reducedMotion:'reduce', serviceWorkers:'block'});
  page.setDefaultTimeout(8000);
  const origin = 'http://localhost';
  const entry = JSON.parse(fs.readFileSync(path.join(app, 'entry.json'), 'utf8'));
  const assets = new Set(['/static/app/compat.js', ...entry.scripts, ...entry.styles, ...(entry.chunks || [])]);
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === '/') return route.fulfill({contentType:'text/html; charset=utf-8', body:document});
    if (!assets.has(url.pathname)) return route.abort();
    return route.fulfill({path:path.join(app, url.pathname.slice('/static/app/'.length))});
  });
  await page.addInitScript(() => {
    window.painted = 0;
    window.addEventListener('message', ({source, data}) => {
      if (source !== window) return;
      if (data?.type === 'game_ready') window.ready = true;
      if (data?.type === 'game_scene') window.painted++;
    });
  });
  const output = [];
  async function capture() {
    const bytes = await page.screenshot({type:'jpeg', quality:87, animations:'disabled', timeout:5000});
    output.push({jpeg:bytes.toString('base64')});
  }
  if (cover) {
    await page.setViewportSize({width:256, height:144});
    await page.evaluate(async svg => {
      document.body.style = 'margin:0;background:#10141f';
      const image = new Image(256,144);
      image.style.objectFit = 'cover';
      image.src = 'data:image/svg+xml;base64,' + svg;
      document.body.appendChild(image);
      await image.decode();
    }, Buffer.from(cover).toString('base64'));
    await capture();
  }
  await page.goto(origin);
  await page.waitForFunction(() => window.ready);
  const frames = scenes.flatMap(message => sizes.map(([width, height]) => ({message, width, height})));
  for (const {message, width, height} of frames) {
    await page.setViewportSize({width,height});
    const before = await page.evaluate(frame => {
      window.postMessage(frame, '*');
      return window.painted;
    }, message);
    await page.waitForFunction(previous => window.painted > previous, before);
    // Let the host measure the new controls and refit the board.
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() =>
      requestAnimationFrame(() => requestAnimationFrame(() => resolve())))));
    if (!cover) {
      // A share image should include raster artwork as well as the inline SVG.
      await page.evaluate(async () => {
        const sources = new Set(Array.from(document.querySelectorAll('svg image'), element =>
          element.getAttribute('href') ?? element.getAttribute('xlink:href')));
        await Promise.all([document.fonts.ready, ...Array.from(sources)
          .filter(source => source?.startsWith('data:image/')).map(source => {
            const image = new Image();
            image.src = source;
            return image.decode();
          })]);
      });
    }
    await capture();
    const bounds = await page.locator('svg [role="button"]').evaluateAll(elements =>
      elements.map(element => {
        const {width,height} = element.getBoundingClientRect();
        return [Math.round(width),Math.round(height)];
      }).sort((a,b) => Math.min(...a) - Math.min(...b)));
    if (bounds.length) output.at(-1).smallest_svg_button_px = bounds[0];
  }
  return output;
}

async function main() {
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  const browser = await chromium.launch();
  try {
    const output = await render(browser, process.argv[2], input);
    process.stdout.write(JSON.stringify(output));
  } finally {
    await browser.close();
  }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
