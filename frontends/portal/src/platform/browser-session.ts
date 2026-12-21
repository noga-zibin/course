import {getItem} from './storage';
import type {Account} from '../core/types';

// Only this same-origin endpoint accepts the HttpOnly recovery cookie. The
// second, random cookie can be removed synchronously even on offline logout.
const lifetime = 90 * 86400;
function browser(base?: string) {
  if (typeof document === 'undefined' || base !== location.origin) return;
  const secure = location.protocol === 'https:';
  if (!secure && !['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)) return;
  const name = (secure ? '__Host-' : '') + 'bp-browser';
  const read = () => document.cookie.split('; ').find(item => item.startsWith(name + '='))?.slice(name.length + 1);
  const write = (value: string) => {
    document.cookie = name + '=' + value + '; Path=/; SameSite=Strict; Max-Age=' +
      (value ? lifetime : 0) + (secure ? '; Secure' : '');
  };
  return {read, write};
}

async function request(action: 'save' | 'restore' | 'forget', headers: Record<string, string> = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 4000);
  try {
    const response = await fetch('/auth/browser-session/' + action, {
      method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
      signal: controller.signal, headers: {'X-BuildPlay-Session': '1', ...headers},
    });
    if (response.ok) return await response.json();
  } finally { clearTimeout(timeout); }
}

let writes = Promise.resolve();
function enqueue(run: () => Promise<void>) {
  writes = writes.then(run).catch(() => {});
}

export function backUpLogin(account: Account, base?: string, switching = false) {
  try {
    const cookie = browser(base);
    if (!cookie) return;
    const binding = (!switching && cookie.read()) ||
      Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
    cookie.write(binding);
    enqueue(async () => {
      if (!navigator.onLine) return;
      const current = await getItem('game-platform.current-account.v1');
      if ((current && current !== account.id) || cookie.read() !== binding) return;
      await request('save', {'X-User-Id': account.id, 'X-User-Password': account.password});
    });
  } catch { /* Cookie restrictions must not prevent a local login. */ }
}

export function forgetLogin(base?: string) {
  try {
    const cookie = browser(base), binding = cookie?.read();
    if (!cookie || !binding) return;
    cookie.write('');
    enqueue(async () => {
      await request('forget', {'X-BuildPlay-Browser': binding});
    });
  } catch { /* Explicit local sign-out remains authoritative. */ }
}

export async function recoverLogin(base?: string): Promise<Account | null> {
  const cookie = browser(base), binding = cookie?.read();
  if (!binding || !cookie || !navigator.onLine) return null;
  const account = await request('restore');
  if (cookie.read() !== binding || !account || !account.id || !account.password) return null;
  return {...account, linked: account.linked_accounts ?? []};
}
