// Application storage is asynchronous on every platform. Native code selects
// storage.native.ts, which keeps slow iOS disk operations on a dedicated Worklet.
interface WebStorage {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
  removeItem(key: string): Promise<void>;
  keys(): Promise<string[]>;
}
import {compactSnapshot} from '../core/cache-policy';
import {accountOverflowMarker, readOverflowAccount, storeOverflowAccount, removeOverflowAccount} from './account-overflow';

const browser: WebStorage = require('../../../../static/shared/device-storage.js');
const accountSnapshot = (key: string) => key.startsWith('buildplay.shared.v1.');
export const {keys} = browser;
export async function getItem(key: string): Promise<string | null> {
  const value = await browser.getItem(key);
  if (!accountSnapshot(key) || value !== accountOverflowMarker) return value;
  const snapshot = await readOverflowAccount(key);
  if (typeof snapshot !== 'string') throw new Error('Saved account data is missing from browser storage.');
  return snapshot;
}
export async function setItem(key: string, value: string): Promise<void> {
  if (accountSnapshot(key) && await browser.getItem(key) === accountOverflowMarker) {
    await storeOverflowAccount(key, value);
  } else {
    await browser.setItem(key, value);
  }
}
export async function removeItem(key: string): Promise<void> {
  if (accountSnapshot(key) && await browser.getItem(key) === accountOverflowMarker) {
    await removeOverflowAccount(key);
  }
  await browser.removeItem(key);
}
export async function writeAccountOverflow(key: string, value: string): Promise<void> {
  if (!accountSnapshot(key) || await browser.getItem(key) === accountOverflowMarker) {
    throw new Error('Browser account overflow is unavailable for this save.');
  }
  // Called with the existing account write lock. Until the marker is written,
  // both old and new tabs continue to see the original localStorage snapshot.
  await storeOverflowAccount(key, value);
  try {
    await browser.setItem(key, accountOverflowMarker);
  } catch (error) {
    await removeOverflowAccount(key).catch(() => {});
    throw error;
  }
}
let serial: Promise<unknown> = Promise.resolve();
export function exclusive<T>(name: string, run: () => Promise<T>): Promise<T> {
  const locks = (globalThis.navigator as any)?.locks;
  if (locks) {
    // Older Portal tabs use this origin-wide lock for their split cache and
    // migration backups. Retain the account lock too, so existing shared-app
    // tabs cannot overwrite a quota recovery with an older account snapshot.
    return locks.request('playroom-portal', () => locks.request(`buildplay-${name}`, run));
  }
  const result = serial.then(run, run); serial = result.catch(() => {}); return result;
}

/** Last resort for a login write after reclaiming public caches. Re-read
 * under the same lock as game saves so pending moves cannot be overwritten. */
export async function makeRoomForLogin(): Promise<boolean> {
  const candidates = [];
  for (const key of (await browser.keys()).filter(accountSnapshot)) {
    const size = (await browser.getItem(key))?.length ?? 0;
    if (size > accountOverflowMarker.length) candidates.push({key, size});
  }
  for (const {key} of candidates.sort((a, b) => b.size - a.size)) {
    const moved = await exclusive(key, async () => {
      const snapshot = await browser.getItem(key);
      if (!snapshot || snapshot.length <= accountOverflowMarker.length) return false;
      const data = JSON.parse(snapshot);
      if (data?.version !== 1 || !data.responses || !data.queues || !data.local) return false;
      try {
        await writeAccountOverflow(key, snapshot);
      } catch {
        const smaller = compactSnapshot(snapshot,key.slice(key.lastIndexOf('.') + 1));
        if (smaller === snapshot) return false;
        await browser.setItem(key, smaller);
      }
      return true;
    }).catch(() => false);
    if (moved) return true;
  }
  return false;
}
