import {copyText} from '../platform/i18n';
import React, {useEffect, useRef, useState} from 'react';
import {Button, LoadingSpinner, Notice, colors, usePendingAction} from './components';
import type {GoogleLoginProps} from './GoogleLogin';
import {loadGoogleIdentity} from '../platform/google-identity';
import {embeddedIOSBrowser} from '../platform/google-browser';
import SafariLogin from './SafariLogin.web';
import {googleRedirectUri, prepareGoogleRedirect} from '../platform/google-redirect';

export default function GoogleLogin(props: GoogleLoginProps) {
  const [blocked, setBlocked] = useState(false);
  const url = props.browserUrl;
  if (url && (!props.clientId || blocked || embeddedIOSBrowser(navigator.userAgent,
    (navigator as Navigator & {standalone?: boolean}).standalone === true))) {
    return <SafariLogin key={url} url={url}/>;
  }
  return <GoogleIdentityButton {...props} onBlocked={setBlocked}/>;
}

function GoogleIdentityButton({clientId, locale, onToken, redirectOrigins, accountId = null, browserUrl, onBlocked}:
  GoogleLoginProps & {onBlocked: (blocked: boolean) => void}) {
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
    const cancel = () => clearTimeout(timer);
    const watch = () => {
      cancel();
      if (browserUrl) timer = setTimeout(() => {
        if (active && !document.hidden) onBlocked(true);
      }, 6000);
    };
    // A Safari-like webview may block the script or ignore the redirect.
    // Never switch the UI if the browser actually left for Google.
    window.addEventListener('pagehide', cancel);
    watch();
    let observer: ResizeObserver | undefined;
    setRendered(false);
    setLoadError('');
    void loadGoogleIdentity('id', buttonLocale.replace('_', '-')).then(() => {
      if (!active) return;
      const google = (window as any).google.accounts.id;
      const redirect = redirectUri ? prepareGoogleRedirect(accountId) : null;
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
      // Resize just the button without restarting the current sign-in attempt.
      let width = 0;
      const render = () => {
        if (!active || !container.clientWidth || width === container.clientWidth) return;
        width = container.clientWidth;
        container.replaceChildren();
        google.renderButton(container, {
          theme: 'filled_black', size: 'large', text: 'continue_with', logo_alignment: 'left',
          width, locale: buttonLocale,
          ...(redirect ? {click_listener: () => { redirect.rememberClick(); watch(); }} : {}),
        });
        cancel();
        setRendered(true);
      };
      render();
      observer = new ResizeObserver(render);
      observer.observe(container);
    }).catch((error: Error) => {
      if (!active) return;
      if (browserUrl) onBlocked(true);
      else setLoadError(copyText(error.message));
    });
    return () => {
      active = false;
      cancel();
      window.removeEventListener('pagehide', cancel);
      observer?.disconnect();
      container.replaceChildren();
    };
  }, [accountId, attempt, buttonLocale, clientId, perform, redirectUri, browserUrl, onBlocked]);

  return <><div style={{display:'flex',flexDirection:'column',alignItems:'center',gap:10,position:'relative'}} aria-busy={pending||(!rendered&&!loadError)}>
    {!rendered&&!loadError&&<div style={{position:'absolute',top:0,height:40,display:'flex',alignItems:'center',pointerEvents:'none'}}><LoadingSpinner color={colors.accent}/></div>}
    <div ref={holder} hidden={Boolean(loadError)} inert={pending} style={{width:'100%',minHeight:40,opacity:pending?.65:1}} />
    {loadError&&<Button secondary onPress={()=>setAttempt(value=>value+1)}>{copyText('Retry')}</Button>}
    {pending&&<LoadingSpinner color={colors.accent}/>}
  </div>{(loadError||error)&&<Notice error>{loadError||error}</Notice>}</>;
}
