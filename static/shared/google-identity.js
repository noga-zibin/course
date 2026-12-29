// The Portal shell and React share one async download. Only the mounted
// provider initializes Google or supplies a login callback and tab proof.
(function (root) {
  if (!root.BuildPlayGoogleIdentity) {
    function isIOSBrowser() {
      return /iPhone|iPad|iPod/.test(navigator.userAgent)
        || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    }

    // Some hosts append an app identifier to Safari. A plain WKWebView
    // omits Safari, as can an installed home screen app.
    function unsupportedGoogleBrowser(userAgent = navigator.userAgent,
      standalone = navigator.standalone === true, ios = isIOSBrowser()) {
      if (standalone) return false;
      if (!ios && !/Android/i.test(userAgent)) return false;
      if (!ios && /;\s*wv\)/i.test(userAgent)) return true;
      return /\b(ChatGPT|Dot|Instagram|FBAN|FBAV|Line|TikTok)\b/i.test(userAgent)
        || (ios && /AppleWebKit\//.test(userAgent) && !/Safari\/|CriOS\/|FxiOS\/|EdgiOS\/|OPiOS\//.test(userAgent));
    }

    // Google replaces its inline button with a hosted frame. Use the frame's
    // exact 500-weight face so the label keeps its width across the swap.
    let buttonFontStarted = false;
    async function preloadButtonFont() {
      if (buttonFontStarted || !root.FontFace || !document.fonts) return;
      buttonFontStarted = true;
      const url = 'https://fonts.gstatic.com/s/googlesans/v62/4UaRrENHsxJlGDuGo1OIlJfC6l_24rlCK1Yo_Iq2vgCI.woff2';
      const face = new FontFace('Google Sans', 'url(' + url + ')', {weight: '500'});
      // Register only after loading so a slow or blocked font never hides text.
      document.fonts.add(await face.load());
    }

    let loading, early;
    function download(feature, language) {
      if (root.google?.accounts?.[feature]) return Promise.resolve();
      if (feature === 'id') void preloadButtonFont().catch(() => {});
      return loading ??= new Promise((resolve, reject) => {
        const script = document.createElement('script');
        const url = new URL('https://accounts.google.com/gsi/client');
        if (language) url.searchParams.set('hl', language);
        script.src = url.href;
        script.async = true;
        const fail = () => {
          clearTimeout(timer);
          script.onload = script.onerror = null;
          loading = undefined;
          script.remove();
          reject(new Error('Could not load Google sign-in. Check your connection.'));
        };
        const timer = setTimeout(fail, 6000);
        script.onload = () => {
          if (!root.google?.accounts?.[feature]) return fail();
          clearTimeout(timer);
          resolve();
        };
        script.onerror = fail;
        document.head.appendChild(script);
      });
    }

    function warmLogin(language) {
      if (loading || early || root.google?.accounts?.id) return;
      if (unsupportedGoogleBrowser()) return;
      early = download('id', language);
      // Preserve an early failure for the button's normal recovery path.
      early.catch(() => {});
    }

    function loadGoogleIdentity(feature, language, retry) {
      // The tournament router can remount the button on arrival. Reuse
      // the same outcome across mounts until the player chooses Retry.
      if (feature !== 'id') return download(feature, language);
      if (retry) early = undefined;
      return early ??= download(feature, language);
    }
    root.BuildPlayGoogleIdentity = {isIOSBrowser, unsupportedGoogleBrowser, warmLogin, loadGoogleIdentity};
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = root.BuildPlayGoogleIdentity;
})(globalThis);
