import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {test} from 'node:test';

test('the website gallery explicitly captures the verified balance after linking again', () => {
  const root = mkdtempSync(join(tmpdir(), 'buildplay-site-visual-'));
  try {
    const portal = resolve(import.meta.dirname, '..');
    const directory = join(root, 'frontends/portal/e2e');
    mkdirSync(directory, {recursive: true});
    const spec = join(directory, 'account-auth.spec.ts');
    copyFileSync(join(portal, 'e2e/account-auth.spec.ts'), spec);
    const line = readFileSync(spec, 'utf8').split('\n')
      .findIndex(text => text.includes('linked-${method}-verified-balance.png')) + 1;
    assert.ok(line > 0, 'missing verified balance screenshot');

    execFileSync(process.execPath, [resolve(portal, '../../scripts/site-visual/prepare.cjs')], {cwd: root});
    // Passing the page keeps this frame even when the first link showed the same balance.
    assert.ok(readFileSync(spec, 'utf8').includes(`await visualCheckpoint(${line},page)`));
  } finally {
    rmSync(root, {recursive: true, force: true});
  }
});
