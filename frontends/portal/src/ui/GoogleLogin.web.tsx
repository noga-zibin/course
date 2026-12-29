import {copyText} from '../platform/i18n';
import React, {useEffect, useRef, useState} from 'react';
import {Button, LoadingSpinner, Notice, colors, usePendingAction} from './components';
import type {GoogleLoginProps} from './GoogleLogin';
import {isIOSBrowser, loadGoogleIdentity} from '../platform/google-identity';
import {googleRedirectUri, prepareGoogleRedirect} from '../platform/google-redirect';

export default function GoogleLogin({clientId, locale, onToken, redirectOrigins, accountId = null}: GoogleLoginProps) {
  const checkVisibility = isIOSBrowser();
  const holder = useRef<HTMLDivElement>(null);
  const callback = useRef(onToken);
  callback.current = onToken;
  const [error, setError] = useState('');
  const [rendered,setRendered]=useState(false);
  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const {pending, perform} = usePendingAction();
  const redirectUri = googleRedirectUri(redirectOrigins);
  const buttonLocale = locale === 'zh' ? 'zh_CN' : locale;

  useEffect(() => {
    const container = holder.current;
    if (!container) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let observer: ResizeObserver | undefined;
    let providerChanges: MutationObserver | undefined;
    let redirecting = false;
    const cancel = () => clearTimeout(timer);
    const unavailable = () => {
      if (!active) return;
      active = false;
      cancel();
      observer?.disconnect();
      providerChanges?.disconnect();
      container.replaceChildren();
      setLoadError(copyText('Could not load Google sign-in. Check your connection.'));
    };
    // renderButton can return successfully with a hidden or empty frame.
    // Recheck the actual control after layout, including when resuming a tab.
    const hasVisibleControl = () =>
      Array.from(container.querySelectorAll<HTMLElement>('iframe,button,[role="button"]')).some(node => {
        const box = node.getBoundingClientRect();
        if (box.width < 20 || box.height < 16) return false;
        for (let el: HTMLElement | null = node; el; el = el.parentElement) {
          const style = getComputedStyle(el);
          if (style.visibility === 'hidden' || style.opacity === '0' || style.pointerEvents === 'none' && el === node) return false;
          if (el === container) break;
        }
        return true;
      });
    const verify = () => {
      if (!active || document.hidden) return;
      if (redirecting || !hasVisibleControl()) unavailable();
      else setRendered(true);
    };
    const watch = () => {
      cancel();
      if (checkVisibility) timer = setTimeout(verify, 6000);
    };
    const resume = () => {
      if (document.hidden) leaving();
      else watch();
    };
    const leaving = () => { redirecting = false; cancel(); };
    window.addEventListener('pagehide', leaving);
    document.addEventListener('visibilitychange', resume);
    watch();
    setRendered(false);
    setLoadError('');
    void loadGoogleIdentity('id', buttonLocale.replace('_', '-'), attempt > 0).then(() => {
      if (!active) return;
      const google = (window as any).google.accounts.id;
      // A redirect requires durable tab proof. If sessionStorage is
      // unavailable, use Google's callback mode without weakening that check.
      const redirect = (() => {
        try { return redirectUri ? prepareGoogleRedirect(accountId) : null; } catch { return null; }
      })();
      if (redirect) {
        google.initialize({client_id: clientId, ux_mode: 'redirect', login_uri: redirectUri, nonce: redirect.nonce});
      } else {
        google.initialize({client_id: clientId, callback: (result: {credential: string}) => {
          if (!active) return;
          void perform(async () => {
            setError('');
            try {
              await callback.current(result.credential);
            } catch (error) {
              if (active) setError((error as Error).message);
            }
          });
        }});
      }
      // The SDK may insert a hidden iframe and reveal it asynchronously.
      // Keep the loading indicator until the control paints or recovery takes over.
      const updateVisibility = () => {
        if (!active) return;
        const visible = !checkVisibility || hasVisibleControl();
        setRendered(visible);
        if (visible) providerChanges?.disconnect();
      };
      if (checkVisibility) providerChanges = new MutationObserver(updateVisibility);
      // Resize just the button without restarting the current sign-in attempt.
      let width = 0;
      const render = () => {
        if (!active || !container.clientWidth || width === container.clientWidth) return;
        width = container.clientWidth;
        container.replaceChildren();
        google.renderButton(container, {
          theme: 'filled_black', size: 'large', text: 'continue_with', logo_alignment: 'left',
          width, locale: buttonLocale,
          ...(redirect ? {click_listener: () => { redirecting = true; watch(); redirect.rememberClick(); }} : {}),
        });
        if (!redirecting) watch();
        providerChanges?.observe(container, {subtree:true, childList:true, attributes:true,
          attributeFilter:['style','class','hidden','width','height']});
        updateVisibility();
      };
      render();
      observer = new ResizeObserver(render);
      observer.observe(container);
    }).catch(unavailable);
    return () => {
      active = false;
      cancel();
      window.removeEventListener('pagehide', leaving);
      document.removeEventListener('visibilitychange', resume);
      observer?.disconnect();
      providerChanges?.disconnect();
      container.replaceChildren();
    };
  }, [accountId, attempt, buttonLocale, clientId, perform, redirectUri, checkVisibility]);

  return <><div style={{display:'flex',flexDirection:'column',alignItems:'center',gap:10,position:'relative'}} aria-busy={pending||(!rendered&&!loadError)}>
    {!rendered&&!loadError&&<div style={{position:'absolute',top:0,height:40,display:'flex',alignItems:'center',pointerEvents:'none'}}><LoadingSpinner color={colors.accent}/></div>}
    {/* Google briefly stacks the hosted frame below its inline button. Limit
        just that overlap to one large button, leaving the final focus ring free. */}
    <style>{'.google-login-slot:has([role="button"]):has(iframe){max-height:40px;overflow:clip}'}</style>
    <div ref={holder} className="google-login-slot" hidden={Boolean(loadError)} inert={pending} style={{width:'100%',minHeight:40,opacity:pending?.65:1}} />
    {loadError&&<Button secondary onPress={()=>setAttempt(value=>value+1)}>{copyText('Retry')}</Button>}
    {pending&&<LoadingSpinner color={colors.accent}/>}
  </div>{(loadError||error)&&<Notice error>{loadError||error}</Notice>}</>;
}
