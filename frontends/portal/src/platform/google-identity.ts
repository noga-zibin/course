let loading: Promise<void> | undefined;

export function loadGoogleIdentity(feature: 'id' | 'oauth2', language?: string): Promise<void> {
  if ((window as any).google?.accounts?.[feature]) return Promise.resolve();
  return loading ??= new Promise<void>((resolve, reject) => {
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
      if (!(window as any).google?.accounts?.[feature]) return fail();
      clearTimeout(timer);
      resolve();
    };
    script.onerror = fail;
    document.head.appendChild(script);
  });
}
