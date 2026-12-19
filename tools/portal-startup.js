// Embedded in the Portal shell so it can run before the app starts.
(() => {
  const retryKey = 'buildplay.portal-startup-retried';
  const entryPath = /^\/static\/app\/_expo\/static\/js\/web\/[a-zA-Z0-9._-]+\.js$/;
  let entryFailed = false;
  let checking = false;

  async function wasReplaced(failed) {
    if (failed.origin !== location.origin || !entryPath.test(failed.pathname)) return false;
    try {
      const response = await fetch('/portal-entry.json', {cache: 'no-store'});
      if (!response.ok) return false;
      const {scripts} = await response.json();
      return Array.isArray(scripts) && scripts.length > 0 &&
        scripts.every(path => typeof path === 'string' && entryPath.test(path)) &&
        !scripts.includes(failed.pathname);
    } catch {
      return false;
    }
  }

  // The early reporter runs first. Take responsibility for marked scripts so
  // version recovery happens before any consent prompt, telemetry or outbox write.
  window.SiteBugReporter?.claimPortalStartup?.();
  window.addEventListener('error', async event => {
    if (!event.target?.matches?.('script[data-portal-entry]')) return;
    entryFailed = true;
    if (checking || navigator.onLine === false) return;
    checking = true;
    const failed = new URL(event.target.src);
    const stale = await wasReplaced(failed);
    checking = false;
    if (!stale) {
      window.SiteBugReporter?.reportIssue('resource_error', {message: failed.pathname, url: failed.href});
      return;
    }
    try {
      if (sessionStorage.getItem(retryKey)) return;
      sessionStorage.setItem(retryKey, '1');
      location.reload();
    } catch { /* Without the retry guard a reload could loop. */ }
  }, true);

  window.addEventListener('load', () => {
    if (!entryFailed) {
      try { sessionStorage.removeItem(retryKey); } catch { /* Storage may be blocked. */ }
    }
  }, {once: true});
})();
