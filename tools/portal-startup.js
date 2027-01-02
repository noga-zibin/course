// Embedded in the Portal shell so it can run before the app starts.
(() => {
  const retryKey = 'buildplay.portal-startup-retried';
  const entryPath = /^\/static\/app\/_expo\/static\/js\/web\/[a-zA-Z0-9._-]+\.js$/;
  let entryFailed = false;
  let checking = false;

  // Auth config is public and independent of locale, account and attribution.
  // Overlap it with the login bundle when the page has no selected account.
  if (navigator.onLine && window.BuildPlayStorage && !new URLSearchParams(location.search).has("club")) {
    window.buildPlayInitialAuth = window.BuildPlayStorage.getItem('game-platform.current-account.v1')
      .then(async selected => {
        if (selected !== null && selected !== 'visitor') return null;
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 4000);
        try {
          const response = await fetch('/auth/config', {
            cache: 'no-store', credentials: 'omit', signal: controller.signal,
          });
          return response.ok ? await response.json() : null;
        } finally {
          clearTimeout(timeout);
        }
      }).catch(() => null);

    // Start Google's async script alongside the app, only on signed-out
    // login routes. This work never delays delivery of the provider list.
    const path = location.pathname;
    const tournament = path.startsWith('/tournament/') &&
      (location.hash === '#signin=google' || new URLSearchParams(location.search).get('utm_campaign') === 'tournament_promotion');
    if ((path === '/portal' && !location.hash) || tournament) {
      void window.buildPlayInitialAuth.then(async config => {
        if (typeof config?.google_client_id !== 'string' || !config.google_client_id) return;
        const saved = await window.BuildPlayStorage.getItem('game-platform.locale.v1').catch(() => null);
        const locale = /^"?([a-z]{2,3}(?:[-_][a-z0-9]{2,8})*)"?$/i.exec(saved || '')?.[1] || 'en';
        window.BuildPlayGoogleIdentity.warmLogin(locale === 'zh' ? 'zh-CN' : locale.replace('_', '-'));
      }).catch(() => {});
    }
  }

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
