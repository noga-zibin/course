import {copyText} from '../platform/i18n';
import React, {useEffect, useState} from 'react';
import {loadGoogleIdentity} from '../platform/google-identity';
import {readGoogleContacts} from '../platform/google-contacts';
import {Button, Notice} from './components';
import type {GoogleContactProps} from './GoogleContactsButton';

const googleScope = 'https://www.googleapis.com/auth/contacts.readonly';

function googleToken(clientId: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const oauth = (window as any).google.accounts.oauth2;
    oauth.initTokenClient({
      client_id: clientId, scope: googleScope, include_granted_scopes: false,
      callback: (result: {access_token?: string; error?: string}) => {
        if (result.access_token && oauth.hasGrantedAllScopes(result, googleScope)) resolve(result.access_token);
        else reject(new Error('Google contact access was not granted.'));
      },
      error_callback: () => reject(new Error('Google authorization did not finish. Please try again.')),
    }).requestAccessToken();
  });
}

export default function GoogleContactsButton({googleId, onImport, busy}: GoogleContactProps) {
  const [googleReady, setGoogleReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setGoogleReady(false);
    setFailed(false);
    const onError = () => { if (active) setFailed(true); };
    if (googleId) void loadGoogleIdentity('oauth2').then(() => active && setGoogleReady(true)).catch(onError);
    return () => {active = false;};
  }, [googleId, attempt]);

  return <>
    {googleId && <Button compact secondary disabled={busy || !googleReady} onPress={() => onImport(async () =>
      readGoogleContacts(await googleToken(googleId)))}>{copyText('Import Google contacts')}</Button>}
    {failed && <><Notice error>{copyText('Could not load contact import.')}</Notice><Button compact secondary onPress={() => setAttempt(n => n + 1)}>{copyText('Retry')}</Button></>}
  </>;
}
