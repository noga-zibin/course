import {communityMatchPath, gamePath, playerLink, tournamentPath} from '../core/links';

// Compare the executing support or tournament login document’s entry
// with the uncached release manifest. Send only the public asset hash.
export async function checkLoginBuild() {
  const script = document.querySelector<HTMLScriptElement>('script[data-portal-entry][src]');
  if (!script) return;
  const entry = new URL(script.src);
  const hash = /^\/static\/app\/_expo\/static\/js\/web\/index-([0-9a-f]{32})\.js$/.exec(entry.pathname)?.[1];
  if (!hash || entry.origin !== location.origin) return;
  const response = await fetch('/portal-entry.json?loginBuild=' + hash, {
    cache:'no-store', credentials:'omit', referrerPolicy:'no-referrer',
  });
  if (!response.ok) return;
  const manifest = await response.json();
  return {hash:hash.slice(0,8), current:Array.isArray(manifest.scripts) && manifest.scripts.includes(entry.pathname)};
}
// Rebuild public destinations without forwarding account or login state.
export function safariLoginDestination(location: URL): string {
  const target = playerLink(location.href, location.origin);
  let path = '/portal';
  if (target?.kind === 'tournament') {
    path = tournamentPath(target.id, target.edition, target.tier, target.facebookGroup) + '#signin=google';
  } else if (target?.kind === 'game' && location.pathname.startsWith('/game/')) {
    path = gamePath(target.id);
  } else if (target?.kind === 'community') {
    path = communityMatchPath(target.id, target.playerCount);
  }
  return new URL(path, location.origin).href;
}
