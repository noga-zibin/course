import {
  AUTH_RESPONSE_STORAGE_KEY,
  authFromHandoffMessage,
  authFromStorageValue,
} from '../core/feature-bundle';
import {getItem, removeItem} from './storage';
import {playerLink,tournamentPath} from '../core/links';

const promotionReturnKey='buildplay.tournament-login-return';

export function rememberTournamentLoginReturn(base:string) {
  try {
    const target=playerLink(window.location.href,base);
    if(target?.kind==='tournament'&&target.facebookGroup){
      const path=tournamentPath(target.id,target.edition,target.tier,target.facebookGroup);
      window.sessionStorage.setItem(promotionReturnKey,JSON.stringify({path,expiresAt:Date.now()+15*60*1000}));
    }
  } catch { /* The current page still works with storage disabled. */ }
}

export function takeTournamentLoginReturn(base:string):string|null {
  try {
    const raw=window.sessionStorage.getItem(promotionReturnKey);
    window.sessionStorage.removeItem(promotionReturnKey);
    if(!raw)return null;
    const {path,expiresAt}=JSON.parse(raw);
    if(typeof path!=='string'||typeof expiresAt!=='number'||expiresAt<Date.now())return null;
    const target=playerLink(path,base);
    return target?.kind==='tournament'&&target.facebookGroup?path:null;
  } catch { return null; }
}

// Web delivery for OAuth and magic link sign-in. The server callback page
// posts the session to its opener and also leaves it in shared device storage, then
// navigates to the portal. Listen for the message and pick up the stored
// copy on load; both paths hand the same AuthResponse to the caller.
export function subscribeAuthHandoff(baseUrl: string, onAuth: (auth: any) => void): () => void {
  if (typeof window === 'undefined' || typeof window.addEventListener !== 'function') return () => {};
  const receive = (event: MessageEvent) => {
    const auth = authFromHandoffMessage(event.data, event.origin, baseUrl);
    if (auth) onAuth(auth);
  };
  window.addEventListener('message', receive);
  return () => window.removeEventListener('message', receive);
}

export async function takeStoredAuthResponse(): Promise<any | null> {
  try {
    const raw = await getItem(AUTH_RESPONSE_STORAGE_KEY);
    if (raw) await removeItem(AUTH_RESPONSE_STORAGE_KEY);
    return authFromStorageValue(raw);
  } catch {
    return null;
  }
}

export function takeMuseReviewResult(): any | null {
  const key = 'buildplay.muse-review-result';
  try {
    const raw = window.sessionStorage.getItem(key);
    if (raw) window.sessionStorage.removeItem(key);
    return authFromStorageValue(raw);
  } catch {
    return null;
  }
}

export function takeOAuthLinkResult(): {provider:string;ticket:string} | null {
  try {
    const storage=window.sessionStorage;
    const raw=storage.getItem('buildplay.oauth-link-result');
    if(!raw)return null;
    storage.removeItem('buildplay.oauth-link-result');
    const state=storage.getItem('buildplay.oauth-link-state');
    storage.removeItem('buildplay.oauth-link-state');
    const result=JSON.parse(raw);
    return state && result?.state===state && typeof result.provider==='string' && typeof result.ticket==='string' ? result : null;
  } catch {
    return null;
  }
}
