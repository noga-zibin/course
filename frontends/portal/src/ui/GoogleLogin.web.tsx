import {copyText} from '../platform/i18n';
import React, {useEffect, useRef, useState} from 'react';
import {LoadingSpinner, Notice, colors, usePendingAction} from './components';
import type {GoogleLoginProps} from './GoogleLogin';
import {loadGoogleIdentity} from '../platform/google-identity';
import {googleRedirectUri, prepareGoogleRedirect} from '../platform/google-redirect';

export default function GoogleLogin({clientId, onToken, redirectOrigins, accountId = null}: GoogleLoginProps) {
  const holder = useRef<HTMLDivElement>(null);
  const callback = useRef(onToken);
  callback.current = onToken;
  const [error, setError] = useState('');
  const {pending, perform} = usePendingAction();
  const redirectUri = googleRedirectUri(redirectOrigins);

  useEffect(() => {
    let active = true;
    void loadGoogleIdentity('id').then(() => {
      if (!active || !holder.current) return;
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
      google.renderButton(holder.current, {
        theme: 'filled_black', size: 'large', width: 280,
        ...(redirect ? {click_listener: redirect.rememberClick} : {}),
      });
    }).catch((error: Error) => active && setError(copyText(error.message)));
    return () => { active = false; };
  }, [accountId, clientId, perform, redirectUri]);

  return <><div style={{display:'flex',alignItems:'center',gap:12}} aria-busy={pending}>
    <div ref={holder} inert={pending} style={{minHeight:44,opacity:pending?.65:1}} />
    {pending&&<LoadingSpinner color={colors.accent}/>}
  </div>{error&&<Notice error>{error}</Notice>}</>;
}
