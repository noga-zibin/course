// Embedded in the Portal shell so it can run before the app starts.
(() => {
  const retryKey = 'buildplay.portal-startup-retried';
  const entryPath = /^\/static\/app\/_expo\/static\/js\/web\/[a-zA-Z0-9._-]+\.js$/;
  let entryFailed = false;
  let checking = false;

  function showReloadPage() {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', showReloadPage, {once: true});
      return;
    }
    if (document.getElementById('portal-startup-recovery')) return;
    const recovery = document.createElement('main');
    recovery.id = 'portal-startup-recovery';
    recovery.lang = 'en';
    recovery.dir = 'ltr';
    recovery.style.cssText = 'position:fixed;inset:0;overflow:auto;padding:24px;background:#10141f;color:#f4f6fa;font:1rem system-ui,sans-serif';
    const heading = document.createElement('h1');
    heading.textContent = 'BuildPlay could not load';
    const button = document.createElement('button');
    button.textContent = 'Reload page';
    button.style.cssText = 'min-height:44px;padding:0 16px;font:inherit';
    button.addEventListener('click', () => location.reload());
    recovery.append(heading, button);
    document.body.append(recovery);
    button.focus();
  }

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
      if (!sessionStorage.getItem(retryKey)) {
        sessionStorage.setItem(retryKey, '1');
        location.reload();
        return;
      }
    } catch { /* Without the retry guard a reload could loop. */ }
    showReloadPage();
  }, true);

  window.addEventListener('load', () => {
    if (!entryFailed) {
      try { sessionStorage.removeItem(retryKey); } catch { /* Storage may be blocked. */ }
    }
  }, {once: true});
})();
