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
