const intentKey = 'buildplay.google-redirect-intent';
const resultKey = 'buildplay.google-redirect-result';

type GoogleRedirectIntent = {
  nonce: string;
  accountId: string | null;
  url: string;
  expiresAt: number;
};

export function googleRedirectUri(origins: readonly string[] = []): string | null {
  const isiOS = /iPhone|iPad|iPod/.test(navigator.userAgent)
    || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  return isiOS && origins.includes(window.location.origin)
    ? window.location.origin + '/auth/google/redirect' : null;
}

export function prepareGoogleRedirect(accountId: string | null) {
  const nonce = Array.from(window.crypto.getRandomValues(new Uint8Array(16)),
    byte => byte.toString(16).padStart(2, '0')).join('');
  const intent: GoogleRedirectIntent = {
    nonce,
    accountId,
    url: window.location.href,
    expiresAt: Date.now() + 10 * 60 * 1000,
  };
  window.sessionStorage.removeItem(resultKey);
  window.sessionStorage.setItem(intentKey, JSON.stringify(intent));
  return {
    nonce,
    rememberClick() {
      window.sessionStorage.setItem(intentKey, JSON.stringify({
        ...intent, url: window.location.href, expiresAt: Date.now() + 10 * 60 * 1000,
      }));
    },
  };
}

export function takeGoogleRedirect(): {ticket: string | null; nonce: string; accountId: string | null} | null {
  try {
    const storage = window.sessionStorage;
    const result = storage.getItem(resultKey);
    if (!result) return null;
    storage.removeItem(resultKey);
    const raw = storage.getItem(intentKey);
    storage.removeItem(intentKey);
    if (!raw) return null;
    const intent: GoogleRedirectIntent = JSON.parse(raw);
    const {ticket} = JSON.parse(result);
    return {
      accountId: intent.accountId,
      nonce: intent.nonce,
      ticket: intent.expiresAt > Date.now() && typeof ticket === 'string' ? ticket : null,
    };
  } catch {
    return null;
  }
}
