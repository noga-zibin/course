// Run only the BuildPlay playground and its checked-in renderer in this browser.
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {chromium, errors} = require('playwright');
const origin = 'https://buildplay-preview.invalid';
const pagePath = '/static/declarative-test.html';
const assets = new Set([
  pagePath, '/static/common.css', '/static/declarative-ui.css', '/static/declarative-test.js',
  '/static/declarative-ui.js', '/static/i18n.js', '/static/shared/device-storage.js',
]);
const desktop = {width: 1366, height: 900};
const phone = {width: 390, height: 844};

async function preview(browser, {staticDir, portalDir, candidate, clicks = []}) {
  const views = [];
  for (const [device, viewport] of Object.entries({desktop, phone})) {
    const context = await browser.newContext({
      viewport, hasTouch: device === 'phone', isMobile: device === 'phone',
      serviceWorkers: 'block', locale: 'en-US',
    });
    try {
      await context.route('**/*', route => {
        const request = route.request();
        const url = new URL(request.url());
        if (url.origin !== origin || request.method() !== 'GET') return route.abort();
        const path = url.pathname;
        if (path.startsWith('/i18n/') || path === '/games/declarative/examples') {
          return route.fulfill({json: {}});
        }
        if (assets.has(path)) return route.fulfill({path: join(staticDir, path.slice(8))});
        if (/^\/static\/app\/(?:compat\.js|_expo\/static\/js\/web\/[\w.-]+\.js)$/.test(path)) {
          return route.fulfill({path: join(portalDir, path.slice(12))});
        }
        return route.abort();
      });
      const page = await context.newPage();
      page.setDefaultTimeout(7000);
      await page.goto(origin + pagePath, {waitUntil: 'domcontentloaded'});
      await page.waitForFunction(() => document.querySelector('#scene').textContent.length > 0);
      // Avoid mistaking the built-in Tic-tac-toe example for the uploaded draft.
      await page.locator('#package-file').evaluate(input => {
        input.addEventListener('change', () => {
          document.querySelector('#scene').textContent = '';
        }, {capture: true, once: true});
      });
      await page.locator('#package-file').setInputFiles({
        name: 'candidate.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(candidate)),
      });
      await page.waitForFunction(() => document.querySelector('#scene').textContent.length > 0 ||
        document.querySelector('#status').dataset.error === 'true');
      const rendered = page.frameLocator('#preview iframe');
      const status = await page.locator('#status').textContent();
      if (await page.locator('#status').getAttribute('data-error') === 'true') {
        return {error: status.slice(0, 1500), device};
      }
      const scene = JSON.parse(await page.locator('#scene').textContent());
      for (const name of clicks) {
        const button = rendered.getByRole('button', {name, exact: true});
        if (device === 'phone') await button.tap();
        else await button.click();
      }
      if (clicks.length) {
        // Moves arrive from the sandboxed frame via postMessage. Allow the
        // final click to return before its message without requiring a move
        // from actions such as opening a menu or selecting a piece.
        try {
          await page.waitForFunction(() => document.querySelector('#messages').textContent.length > 0,
            null, {timeout: 2500});
        } catch (error) {
          if (!(error instanceof errors.TimeoutError)) throw error;
        }
      }
      const actions = (await rendered.getByRole('button').allTextContents()).slice(0, 24);
      views.push({device, viewport, pieces: scene.pieces?.length || 0, targets: scene.targets?.length || 0,
        actions: actions.map(text => text.trim().slice(0, 100)),
        emitted_moves: (await page.locator('#messages').textContent()).slice(0, 2000)});
    } catch (error) {
      return {error: error.message.split('\n')[0].slice(0, 1500), device};
    } finally {
      await context.close();
    }
  }
  return {views};
}

async function main() {
  const input = JSON.parse(readFileSync(0, 'utf8'));
  const browser = await chromium.launch();
  try {
    const report = await preview(browser, {...input, staticDir: '/run/buildplay-preview/static',
      portalDir: '/run/buildplay-preview/portal'});
    process.stdout.write(JSON.stringify(report));
  } finally {
    await browser.close();
  }
}

module.exports = {preview};
if (require.main === module) main().catch(() => { process.exitCode = 1; });
