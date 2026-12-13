import {expect, test} from '@playwright/test';
import {resolve} from 'node:path';
import {readFileSync} from 'node:fs';

test('the builder loads a draft in the Playwright game playground', async ({browser}, info) => {
  test.skip(info.project.name !== 'chromium', 'The preview checks both viewport sizes itself.');
  const root = resolve(__dirname, '../../..');
  const {preview} = require('../../../tools/builder-playwright.cjs');
  const source = JSON.parse(readFileSync(resolve(root, 'examples/agent-game.json'), 'utf8'));
  const candidate = {declarative_ui: source.declarative_ui, unit_tests: {cases: [source.unit_tests.cases[0]]}};
  const report = await preview(browser, {
    staticDir: resolve(root, 'static'), portalDir: resolve(root, 'static/app'), candidate, clicks: ['Add one'],
  });
  expect(report.error, JSON.stringify(report)).toBeUndefined();
  expect(report.views.map((view: {device: string}) => view.device)).toEqual(['desktop', 'phone']);
  for (const view of report.views) {
    expect(view.emitted_moves).toContain('"type": "make_move"');
  }
});
