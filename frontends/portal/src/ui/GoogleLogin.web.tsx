import {copyText} from '../platform/i18n';
import React, {useEffect, useRef, useState} from 'react';
import {Button, LoadingSpinner, Notice, colors, usePendingAction} from './components';
import type {GoogleLoginProps} from './GoogleLogin';
import {loadGoogleIdentity} from '../platform/google-identity';
import {googleRedirectUri, prepareGoogleRedirect} from '../platform/google-redirect';

export default function GoogleLogin({clientId, locale, onToken, onReady, redirectOrigins, accountId = null}: GoogleLoginProps) {
  const holder = useRef<HTMLDivElement>(null);
  const callback = useRef(onToken);
  callback.current = onToken;
  const [error, setError] = useState('');
  const [rendered,setRendered]=useState(false);
  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const {pending, perform} = usePendingAction();
  useEffect(()=>{onReady?.(rendered||!!loadError);},[onReady,rendered,loadError]);
  const redirectUri = googleRedirectUri(redirectOrigins);
  const buttonLocale = locale === 'zh' ? 'zh_CN' : locale;

  useEffect(() => {
    const container = holder.current;
    if (!container) return;
    let active = true;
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
          ...(redirect ? {click_listener: redirect.rememberClick} : {}),
        });
        setRendered(true);
      };
      render();
      observer = new ResizeObserver(render);
      observer.observe(container);
    }).catch((error: Error) => active && setLoadError(copyText(error.message)));
    return () => {
      active = false;
      observer?.disconnect();
      container.replaceChildren();
    };
  }, [accountId, attempt, buttonLocale, clientId, perform, redirectUri]);

  return <><div style={{display:'flex',flexDirection:'column',alignItems:'center',gap:10,position:'relative'}} aria-busy={pending||(!rendered&&!loadError)}>
    {!rendered&&!loadError&&<div style={{position:'absolute',top:0,height:40,display:'flex',alignItems:'center',pointerEvents:'none'}}><LoadingSpinner color={colors.accent}/></div>}
    <div ref={holder} hidden={Boolean(loadError)} inert={pending} style={{width:'100%',minHeight:40,opacity:pending?.65:1}} />
    {loadError&&<Button secondary onPress={()=>setAttempt(value=>value+1)}>{copyText('Retry')}</Button>}
    {pending&&<LoadingSpinner color={colors.accent}/>}
  </div>{(loadError||error)&&<Notice error>{loadError||error}</Notice>}</>;
}
