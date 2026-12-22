import {copyText} from '../platform/i18n';
import React from 'react';
import {Button} from './components';
export type GoogleLoginProps = {
  clientId: string;
  onReady?: (ready:boolean)=>void;
  locale: string;
  redirectOrigins?: readonly string[];
  accountId?: string | null;
  onToken: (token: string) => Promise<unknown>;
  onBrowserLogin: () => Promise<unknown>;
  onNativeLogin: (getToken: () => Promise<string | null>) => Promise<unknown>;
};

export default function GoogleLogin({onBrowserLogin}: GoogleLoginProps) {
  return <Button secondary onPress={onBrowserLogin}>{copyText('Continue with a verified login in your browser')}</Button>;
}
