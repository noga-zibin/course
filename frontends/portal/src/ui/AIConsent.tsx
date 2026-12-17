import React,{useEffect,useState} from 'react';
import {View} from 'react-native';
import {getItem,removeItem,setItem} from '../platform/storage';
import {copyText} from '../platform/i18n';
import {Button,Copy,Dialog,Notice,Row,Title} from './components';

// A change of provider or sharing scope must prompt again.
export const builderKey=(base:string,id:string)=>'buildplay.ai.builder.openai.v1.'+JSON.stringify([base,id]);
export async function builderAllowed(key:string){
  try{return await getItem(key)==='allowed';}catch{return false;}
}
export const allowBuilder=(key:string)=>setItem(key,'allowed');

export function AISettings({consentKey}:{consentKey:string}){
  const [allowed,setAllowed]=useState<boolean|null>(null);
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    let current=true;
    void getItem(consentKey).then(value=>{if(current)setAllowed(value==='allowed');},
      ()=>{if(current)setFailed(true);});
    return ()=>{current=false;};
  },[consentKey]);
  return <View style={{gap:8}}>
    <Title small>{copyText('AI game builder')}</Title>
    {failed&&<Notice error>{copyText('Could not access AI preferences. Please try again.')}</Notice>}
    {allowed===false?<Copy small>{copyText('BuildPlay will ask before sharing your next builder message with OpenAI.')}</Copy>
      :allowed||failed?<>
        <Copy small>{copyText('Withdrawal applies to future builder messages on this device. It cannot recall data already sent.')}</Copy>
        <Button secondary compact onPress={async()=>{
          try{await removeItem(consentKey);setFailed(false);setAllowed(false);}
          catch{setFailed(true);}
        }}>{copyText('Withdraw builder consent')}</Button>
      </>:null}
  </View>;
}

export const reportNotice='Allow BuildPlay to share this report, any screenshot or files, account details and diagnostic logs with OpenAI for review and repair? Offline reports send when you reconnect.';
export const feedbackNotice='Allow BuildPlay to share this conversation and attached files with OpenAI to build games, investigate reports and respond?';

export function AIConfirmation({builder=false,inline=false,cancel,confirm,busy}:{
  builder?:boolean;inline?:boolean;cancel:()=>void;confirm:()=>Promise<void>;busy:boolean;
}){
  const content=<>
    <Copy>{copyText(builder
      ?'BuildPlay sends your builder messages, conversation history and files to OpenAI to create and edit games. Allow this for your account on this device? You can withdraw in Account. Playing and chatting do not require access.'
      :inline?reportNotice:feedbackNotice)}</Copy>
    <Row>
      <Button secondary disabled={busy} onPress={cancel}>{copyText('Cancel')}</Button>
      <Button disabled={busy} onPress={confirm}>{copyText('Allow and send')}</Button>
    </Row>
  </>;
  return inline?<View style={{gap:12}}>{content}</View>
    :<Dialog visible title={copyText('Share with OpenAI?')} onClose={busy?undefined:cancel}>{content}</Dialog>;
}
