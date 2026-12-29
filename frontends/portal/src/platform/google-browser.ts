import {playerLink, tournamentPath} from '../core/links';

export function isIOSBrowser() {
  return /iPhone|iPad|iPod/.test(navigator.userAgent)
    || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
}

// Some hosts append an app identifier to a Safari UA. A default WKWebView
// instead omits Safari. Home screen apps can also omit it.
export function embeddedIOSBrowser(userAgent: string, standalone: boolean) {
  if (standalone) return false;
  return /\b(ChatGPT|Dot|Instagram|FBAN|FBAV|Line|TikTok)\b/i.test(userAgent)
    || (/AppleWebKit\//.test(userAgent) && !/Safari\/|CriOS\/|FxiOS\/|EdgiOS\/|OPiOS\//.test(userAgent));
}

// Rebuild only a recognized player destination. Never copy the raw query,
// account handoff, or a return URL into another browser or the clipboard.
export function browserDestination(href: string, origin: string): string | null {
  const url = new URL(href);
  if (url.origin !== origin || url.username || url.password || !/^https?:$/.test(url.protocol)) return null;
  const fragment = new URLSearchParams(url.hash.slice(1));
  if (url.pathname === '/auth/app-login' || ['app-login', 'link-email', 'link-oauth'].some(key => fragment.has(key))) return null;
  const link = playerLink(href, origin);
  const target = new URL('/portal', origin);
  if (link?.kind === 'tournament') {
    // A tournament is public. Reopen the login dialog on arrival without
    // forwarding any incoming query or fragment as a sign-in instruction.
    return new URL(tournamentPath(link.id, link.edition, link.tier) + '#signin=google', origin).href;
  }
  if (link && /^\/(game|community|match|i|invite|user)\//.test(url.pathname)) {
    target.pathname = url.pathname;
  } else if (link?.kind === 'screen') {
    if (url.pathname === '/') target.pathname = '/';
    // Preserve canonical screens even when playerLink resolved a legacy alias.
    // Unknown fragments also resolve to games, so keep the bare URL for those.
    if (link.id !== 'games' || url.hash === '#games') target.hash = link.id;
  } else if (link && link.kind !== 'public' && link.kind !== 'app-login') {
    target.hash = new URLSearchParams({[link.kind]: link.id}).toString();
  }
  return target.href;
}

// Safari's custom scheme is HTTPS-only. Leave local HTTP development URLs alone.
export function safariHref(destination: string) {
  return destination.startsWith('https:') ? 'x-safari-' + destination : destination;
}
