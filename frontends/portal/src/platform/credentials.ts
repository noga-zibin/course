import {recoverLogin} from './browser-session';
import {accountStorageKey,cleanAccounts} from '../core/account-data';
import * as storage from './storage';
import {accountOverflowMarker, readOverflowAccount, removeOverflowAccount, storeOverflowAccount} from './account-overflow';
import {isQuotaError, translationEvictions} from './recoverable-cache';
import type { Account } from '../core/types';
export const ACCOUNTS_KEY = 'game-platform.accounts.v1';
export const CURRENT_KEY = 'game-platform.current-account.v1';
// Browser storage is already isolated by the serving API origin. Keep these
// established keys shared with Admin and the existing browser sign-in flow.
async function writeAccountSetting(key: string, value: string): Promise<void> {
  try {
    await storage.setItem(key, value);
  } catch (error) {
    if (!isQuotaError(error)) throw error;
    const candidates = await translationEvictions(storage);
    candidates.sort((a, b) => a.at - b.at || a.key.localeCompare(b.key));
    for (const candidate of candidates) {
      await storage.removeItem(candidate.key);
      try {
        await storage.setItem(key, value);
        return;
      } catch (retryError) {
        if (!isQuotaError(retryError)) throw retryError;
      }
    }
    // Translations can already be gone when downloaded matches fill the
    // browser store. Move a snapshot intact before retrying the small write.
    while (await storage.makeRoomForLogin()) {
      try { await storage.setItem(key, value); return; }
      catch (retryError) { if (!isQuotaError(retryError)) throw retryError; }
    }
    throw error;
  }
}

// This independent hint can request a fresh read, never authenticate a user.
// Keep all credentials and the authoritative selection in their original keys.
const loginHint = 'buildplay.saved-login.v1';
const retryKey = 'buildplay.login-retried';
function rememberLogin(selected: boolean) {
  if (typeof window === 'undefined') return;
  const update = selected ? storeOverflowAccount(loginHint, '1') : removeOverflowAccount(loginHint);
  void update.catch(() => {});
  try { window.sessionStorage.removeItem(retryKey); } catch { /* Optional retry guard. */ }
}
export async function saveCurrentAccount(id: string, _base?: string) {
  await writeAccountSetting(CURRENT_KEY, id);
  rememberLogin(id !== 'visitor');
}
export const loadCurrentAccount = (_base?: string) => storage.getItem(CURRENT_KEY);
export async function loadAccounts(_base?: string): Promise<Account[]> {
  const text = await storage.getItem(ACCOUNTS_KEY);
  const value = text ? JSON.parse(text) : [];
  if (!Array.isArray(value)) throw new Error('Saved accounts need recovery');
  const accounts = cleanAccounts(value.filter(a => a?.account_type!=='club' && typeof a?.id === 'string' && typeof a.password === 'string'));
  if (value.some(a => a && Object.hasOwn(a, 'referral_code'))) {
    await saveAccounts(accounts).catch(() => {});
  }
  return accounts;
}
export async function saveAccounts(accounts: Account[], _base?: string): Promise<void> {
  await writeAccountSetting(ACCOUNTS_KEY, JSON.stringify(cleanAccounts(accounts)));
}

const wait = (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms));

async function needsRecoverySnapshotMarker(key: string) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      storage.getItem(key).then(async value => {
        if (value !== null) return false;
        const snapshot = await readOverflowAccount(key).catch(() => null);
        return typeof snapshot === 'string';
      }),
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error('Saved account data did not respond.')), 4000);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

async function retryInFreshPage() {
  // If the whole document sees empty storage, get a fresh document at
  // the same URL. Leave pending Google redirects for the recovered page.
  try {
    if (window.sessionStorage.getItem(retryKey) || !navigator.onLine) return;
    window.sessionStorage.setItem(retryKey, '1');
    window.location.reload();
    await wait(2000); // A cancelled navigation must not block the login screen forever.
  } catch { /* Storage may be blocked. Never reload without a guard. */ }
}

export async function loadSavedLogin(base?: string, allowRecovery = true): Promise<[Account[], string | null]> {
  // Retry both keys together. A failed selection read must never look like
  // an old install without a selection, which would select account zero.
  let expected: Promise<boolean> | undefined;
  let legacy = true;
  let saved: [Account[], string | null] | undefined;
  for (const delay of [0, 80, 250]) {
    if (delay) await wait(delay);
    saved = await Promise.all([loadAccounts(base), loadCurrentAccount(base)]).catch(() => undefined);
    if (saved?.[1] !== null) legacy = false;
    if (saved) {
      const [accounts, id] = saved;
      if (id === 'visitor' || accounts.some(account => account.id === id)) {
        rememberLogin(id !== 'visitor');
        return saved;
      }
    }
    // Consult the hint only on a miss. Keep startup bounded even if the
    // browser cannot open IndexedDB.
    expected ??= Promise.race([readOverflowAccount(loginHint), wait(300)])
      .then(value => value === '1', () => false);
    if (delay && legacy && saved && !saved[0].length && !(await expected)) break;
  }
  if (await expected) await retryInFreshPage();
  // A removed login, empty saved list or explicit logout wins over a cookie.
  // Recheck after the round trip in case another tab selected an account.
  if (allowRecovery && legacy && saved && !saved[0].length && await storage.getItem(ACCOUNTS_KEY) === null) {
    const account = await recoverLogin(base).catch(() => null);
    if (account) {
      const restored = await storage.exclusive('recover-login', async () => {
        if (await loadCurrentAccount(base) !== null || await storage.getItem(ACCOUNTS_KEY) !== null) return false;
        // Erasing the primary store can also lose the pointer to an intact
        // overflow save. Only reconnect the recovered account's own snapshot.
        const key = accountStorageKey(base,account.id);
        // Reading an existing marker can also stall in IndexedDB. Keep the
        // login unpublished and release the shared lock if either read stalls.
        if (await needsRecoverySnapshotMarker(key)) await storage.setItem(key,accountOverflowMarker);
        if (await loadCurrentAccount(base) !== null || await storage.getItem(ACCOUNTS_KEY) !== null) return false;
        await storage.setItem(ACCOUNTS_KEY, JSON.stringify(cleanAccounts([account])));
        await storage.setItem(CURRENT_KEY, account.id);
        return true;
      });
      if (restored) { rememberLogin(true); return [[account], account.id]; }
      return Promise.all([loadAccounts(base), loadCurrentAccount(base)]);
    }
  }
  if (!saved || (saved[1] === null && (!legacy || await expected))) {
    throw new Error('Saved accounts need recovery');
  }
  return saved;
}
