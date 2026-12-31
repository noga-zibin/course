export const publicPages = ['/privacy','/delete-account','/support','/terms','/child-safety','/game-index'] as const;
export const gamePath = (codeOrId: string) => '/game/' + encodeURIComponent(codeOrId);
export type PublicPage = {kind:'public'; id:typeof publicPages[number]; lang?:string};

export type CommunityLink = {kind:'community'; id:string; playerCount?:number};

export type TournamentTier = 'regular' | 'gift_card';
export type TournamentLink = {kind:'tournament'; id:string; edition?:string; tier?:TournamentTier; facebookGroup?:string};

export function tournamentPath(code: string, edition?: string, tier?:TournamentTier, facebookGroup?:string) {
  const query = new URLSearchParams();
  if(edition)query.set('edition',edition);
  if(tier==='regular')query.set('tier',tier);
  if(facebookGroup){
    query.set('utm_source','facebook');
    query.set('utm_medium','social');
    query.set('utm_campaign','tournament_promotion');
    query.set('facebook_group',facebookGroup);
  }
  const suffix=query.toString();
  return '/tournament/' + encodeURIComponent(code) + (suffix?'?'+suffix:'');
}

export type PlayerLink = {kind:'puzzle'; id:string} | PublicPage | CommunityLink | TournamentLink | {kind: 'match'; id: string}
  | {kind: 'game' | 'invite' | 'rematch' | 'chat' | 'friend' | 'feedback' | 'approvals' | 'user' | 'app-login'; id: string}
  | {kind: 'screen'; id: 'games' | 'matches' | 'local' | 'chats' | 'calls' | 'store' | 'daily-seed' | 'streak' | 'leaderboard' | 'record' | 'build' | 'feedback' | 'approvals' | 'analytics'};

const productionOrigins = ['https://buildplay.fun', 'https://www.buildplay.fun'];

export function trustedPlayerUrl(raw: string, baseUrl: string): URL | null {
  try {
    const base = new URL(baseUrl), url = new URL(raw, base);
    if (url.username || url.password) return null;
    if (url.protocol === 'buildplay:') return url;
    if (!['https:', 'http:'].includes(url.protocol)) return null;
    return url.origin === base.origin || (productionOrigins.includes(base.origin) && productionOrigins.includes(url.origin)) ? url : null;
  } catch { return null; }
}

/** Shared by cold starts, native URL events and browser history navigation. */
export function playerLink(raw: string, baseUrl: string): PlayerLink | null {
  const url = trustedPlayerUrl(raw, baseUrl);
  if (!url) return null;
  const path = url.protocol === 'buildplay:' && url.hostname === 'match' ? `/match${url.pathname}` : url.pathname;
  if (url.protocol === 'https:' || url.protocol === 'http:') {
    const canonical = path.replace(/^\/static\/(privacy|delete-account)\.html$/, '/$1').replace(/\/$/, '');
    const id = publicPages.find(page => page === canonical);
    if (id) {
      // Never forward account handoff fragments or tracking parameters into the reader.
      const lang = url.searchParams.get('lang');
      return lang && /^[a-z]{2}([-_][a-z]{2,4})?$/i.test(lang) ? {kind:'public',id,lang} : {kind:'public',id};
    }
  }
  const puzzle = /^\/puzzle\/[A-Za-z0-9_-]{1,128}\/[1-9]\d{0,8}\/\d{4}-\d{2}-\d{2}\/(?:0|[1-9]\d{0,7})$/.exec(path);
  if (puzzle) return {kind:'puzzle', id:path};
  const community = /^\/community\/([a-z0-9]+(?:-[a-z0-9]+)*)(?:\/(10|[1-9]))?\/?$/.exec(path);
  if (community && community[1].length <= 64) {
    return community[2] ? {kind:'community', id:community[1], playerCount:Number(community[2])}
      : {kind:'community', id:community[1]};
  }
  const tournament = /^\/tournament\/([a-z0-9]+(?:-[a-z0-9]+)*)\/?$/.exec(path);
  if (tournament && tournament[1].length <= 64) {
    const edition = url.searchParams.get('edition');
    const tier=url.searchParams.get('tier');
    const group=url.searchParams.get('facebook_group')?.trim();
    const facebookGroup=tier!=='regular'&&url.searchParams.get('utm_source')==='facebook'&&
      url.searchParams.get('utm_campaign')==='tournament_promotion'&&group&&Array.from(group).length<=120&&
      !/[\p{Cc}\p{Cf}]/u.test(group)?group:undefined;
    return {kind:'tournament',id:tournament[1],edition:edition&&/^[a-f0-9]{32}$/.test(edition)?edition:undefined,
      ...(tier==='regular'?{tier}:{}),...(facebookGroup?{facebookGroup}:{})};
  }
  const game = /^\/game\/([A-Za-z0-9_-]{1,128})\/?$/.exec(path);
  if (game) return {kind: 'game', id: game[1]};
  const user = /^\/user\/([a-z]{4,})\/?$/.exec(path);
  if (user) return {kind: 'user', id: user[1]};
  const canonicalInvite = /^\/match\/([a-z]+)\/?$/.exec(path);
  if (canonicalInvite) return {kind: 'invite', id: canonicalInvite[1]};
  const legacyInvite = /^\/(?:i|invite)\/([A-Za-z0-9_-]{1,128})\/?$/.exec(path);
  if (legacyInvite) return {kind: 'invite', id: legacyInvite[1]};
  const fragment = new URLSearchParams(url.hash.slice(1));
  if (path === '/auth/app-login') {
    const id = fragment.get('app-login');
    return id && /^[A-Za-z0-9_-]{1,128}$/.test(id) ? {kind: 'app-login', id} : null;
  }
  if (!['', '/', '/portal', '/portal/', '/static/portal.html', '/static/welcome.html', '/static/app/', '/static/app/index.html'].includes(path)) return null;
  const feedback=fragment.get('feedback');
  if(feedback&&/^[a-f0-9]{32}$/.test(feedback))return {kind:'feedback',id:feedback};
  const approval=fragment.get('approvals');
  if(approval&&/^[A-Za-z0-9_-]{1,200}$/.test(approval))return {kind:'approvals',id:approval};
  for (const kind of ['app-login', 'rematch', 'invite', 'match', 'game', 'chat', 'friend'] as const) {
    const id = fragment.get(kind) || (kind !== 'app-login' ? url.searchParams.get(kind) : null);
    if (id && /^[A-Za-z0-9_-]{1,128}$/.test(id)) return {kind, id};
  }
  const screen = url.hash.slice(1);
  if (screen === 'daily-seed' || screen === 'daily-challenge') return {kind:'screen',id:'games'};
  if (screen === 'achievements') return {kind:'screen',id:'record'};
  if (['games', 'matches', 'local', 'chats', 'calls', 'store', 'daily-seed', 'streak', 'leaderboard', 'record', 'build', 'feedback', 'approvals', 'analytics'].includes(screen)) return {kind: 'screen', id: screen as 'games' | 'matches' | 'local' | 'chats' | 'calls' | 'store' | 'daily-seed' | 'streak' | 'leaderboard' | 'record' | 'build' | 'feedback' | 'approvals' | 'analytics'};
  // A bare web Portal address and retired destinations open the catalog.
  return screen || url.protocol !== 'buildplay:' ? {kind: 'screen', id: 'games'} : null;
}

export function friendInviteUrl(code: string | undefined, baseUrl: string): string | null {
  if (!code || !/^[a-z]{4,}$/.test(code)) return null;
  try { return new URL('/user/' + code, baseUrl).href; } catch { return null; }
}

// A match code can grow beyond four letters as short codes are allocated.
// Only extract the code from a trusted match URL. Never navigate to pasted text.
export function matchCodeFromInput(input: string, baseUrl: string): string | null {
  const value = input.trim();
  if (/^[a-z]{4,}$/i.test(value)) return value.toLowerCase();
  const target = playerLink(value, baseUrl);
  return target?.kind === 'invite' && /^[a-z]{4,}$/.test(target.id) ? target.id : null;
}

export function communityMatchPath(code: string, playerCount?: number): string {
  return '/community/' + encodeURIComponent(code) + (playerCount === undefined ? '' : '/' + playerCount);
}

export function matchInvitePath(code: string): string | null {
  return /^[a-z]+$/.test(code) ? `/match/${code}` : null;
}

export function matchInviteUrl(code: string, baseUrl: string): string | null {
  const path = matchInvitePath(code);
  if (!path) return null;
  try { return new URL(path, baseUrl).href; } catch { return null; }
}

// A chat message or document must never perform an account handoff.
export function inAppDestination(raw:string,base:string):PlayerLink|null {
  if(!/^https:\/\//i.test(raw))return null;
  const url=trustedPlayerUrl(raw,base);
  if(!url)return null;
  const fragment=new URLSearchParams(url.hash.slice(1));
  if(['link-email','link-oauth','app-login'].some(key=>fragment.has(key)))return null;
  return playerLink(raw,base);
}
