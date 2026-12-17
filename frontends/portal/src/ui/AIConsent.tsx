import React from 'react';
import {View} from 'react-native';
import {copyText} from '../platform/i18n';
import {Button,Copy,Dialog,Row} from './components';

export const reportNotice='Allow BuildPlay to share this report, any screenshot or files, account details and diagnostic logs with OpenAI for review and repair? Offline reports send when you reconnect.';
export const feedbackNotice='Allow BuildPlay to share this conversation and attached files with OpenAI to build games, investigate reports and respond?';

export function AIConfirmation({inline=false,cancel,confirm,busy}:{
  inline?:boolean;cancel:()=>void;confirm:()=>Promise<void>;busy:boolean;
}){
  const content=<>
    <Copy>{copyText(inline?reportNotice:feedbackNotice)}</Copy>
    <Row>
      <Button secondary disabled={busy} onPress={cancel}>{copyText('Cancel')}</Button>
      <Button disabled={busy} onPress={confirm}>{copyText('Allow and send')}</Button>
    </Row>
  </>;
  return inline?<View style={{gap:12}}>{content}</View>
    :<Dialog visible title={copyText('Share with OpenAI?')} onClose={busy?undefined:cancel}>{content}</Dialog>;
}
