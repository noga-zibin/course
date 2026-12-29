import React,{useEffect,useState} from 'react';
import {View} from 'react-native';
import {accountConsents,reportScope,type Choices} from '../core/bug-report-outbox';
import type {Account} from '../core/types';
import {isOnline} from '../platform/connectivity';
import {useAutomaticSettings} from './AutomaticReports';
import {copyText} from '../platform/i18n';
import {Button,Copy,Dialog,Notice,Row} from './components';
import {NavigationGlyph} from './NavigationGlyph';

export const reportNotice='Allow BuildPlay to share this report, any screenshot or files, account details and diagnostic logs with OpenAI for review and repair? Offline reports send when you reconnect.';
export const feedbackNotice='Allow BuildPlay to share this and future Build conversations and attachments with OpenAI to build games, investigate reports and respond?';

export function useBuildConsent(base:string,account:Account|null,purpose:'build'|'report'='build'){
  const key=reportScope(base,account?.id);
  const client=accountConsents(base,account);
  const [review,setReview]=useState<{key:string;remember:boolean}|null>(null);
  const authorize=async(approved:boolean)=>{
    if(approved&&review?.key===key){
      if(review.remember)await client!.change(purpose,true);
      setReview(null);
      return true;
    }
    const remember=!!client&&isOnline();
    if(client&&remember&&(await client.read())[purpose]?.startsWith('allow:'))return true;
    setReview({key,remember});
    return false;
  };
  const dialog=(busy:boolean,confirm:()=>Promise<void>)=>review?.key===key?
    <AIConfirmation inline={purpose==='report'} remember={review.remember} busy={busy} cancel={()=>setReview(null)} confirm={confirm}/>:null;
  return {authorize,dialog};
}

const sharingCopy={
  build:'You allowed BuildPlay to share Build conversations and attachments with OpenAI.',
  agent:'You allowed your personal agent to share requests and player context with OpenAI.',
  report:'You allowed BuildPlay to share bug reports, screenshots and diagnostics with OpenAI.',
};
function PermissionsDrawer({children}:{children:React.ReactNode}){
  const [open,setOpen]=useState(false);
  const label=copyText('Permissions');
  return <>
    <Button compact secondary label={label} expanded={open} onPress={()=>setOpen(value=>!value)}
      icon={<NavigationGlyph kind={open?'chevronUp':'chevronDown'} size={16}/>}>{label}</Button>
    {open&&children}
  </>;
}

export function BuildSharingSettings({base,account,collapsible=false}:{base:string;account:Account;collapsible?:boolean}){
  const client=accountConsents(base,account)!;
  const [choices,setChoices]=useState<Choices>({});
  const [failed,setFailed]=useState(false);
  const [retry,setRetry]=useState(0);
  const [busy,setBusy]=useState(false);
  useEffect(()=>{
    let current=true;
    void client.read().then(value=>{if(current){setChoices(value);setFailed(false);}},
      ()=>{if(current)setFailed(true);});
    return ()=>{current=false;};
  },[base,account.id,retry]);
  const granted=(Object.keys(sharingCopy) as (keyof typeof sharingCopy)[]).filter(k=>choices[k]?.startsWith('allow:'));
  // Keep observing report decisions even while the drawer is closed.
  const automatic=useAutomaticSettings(base,account,choices);
  if(!granted.length&&!failed&&!automatic)return null;
  const settings=<>
    {(granted.length>0||failed)&&<View style={{gap:8}}>
      {failed&&<><Notice error>{copyText('Could not access AI preferences. Please try again.')}</Notice>
        <Button compact secondary onPress={()=>setRetry(n=>n+1)}>{copyText('Try again')}</Button></>}
      {granted.map(purpose=><View key={purpose} style={{gap:8}}>
        <Copy small>{copyText(sharingCopy[purpose])}</Copy>
        <Button compact secondary disabled={busy} onPress={async()=>{
          setBusy(true);
          try{setChoices(await client.change(purpose,false));setFailed(false);}
          catch{setFailed(true);}finally{setBusy(false);}
        }}>{copyText('Ask again next time')}</Button>
      </View>)}
    </View>}
    {automatic}
  </>;
  return collapsible?<PermissionsDrawer>{settings}</PermissionsDrawer>:settings;
}

export function AIConfirmation({inline=false,remember=true,cancel,confirm,busy}:{
  inline?:boolean;remember?:boolean;cancel:()=>void;confirm:()=>Promise<void>;busy:boolean;
}){
  const content=<>
    <Copy>{copyText(inline?remember?'Allow BuildPlay to share this and future reports, screenshots, files, account details and diagnostic logs with OpenAI for review and repair?':reportNotice:
      remember?feedbackNotice:'Allow BuildPlay to share this Build request and attachments with OpenAI when you reconnect?')}</Copy>
    {remember&&<Copy small>{copyText('This applies across devices. You can change it in Account.')}</Copy>}
    <Row>
      <Button secondary disabled={busy} onPress={cancel}>{copyText('Cancel')}</Button>
      <Button disabled={busy} onPress={confirm}>{copyText('Allow and send')}</Button>
    </Row>
  </>;
  return inline?<View style={{gap:12}}>{content}</View>
    :<Dialog visible title={copyText('Share with OpenAI?')} onClose={busy?undefined:cancel}>{content}</Dialog>;
}
