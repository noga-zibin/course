import React,{useEffect,useState} from 'react';
import {View} from 'react-native';
import {copyText} from '../platform/i18n';
import {getItem,removeItem,setItem} from '../platform/storage';
import {Button,Copy,Dialog,Notice,Row} from './components';

export const reportNotice='Allow BuildPlay to share this report, any screenshot or files, account details and diagnostic logs with OpenAI for review and repair? Offline reports send when you reconnect.';
export const feedbackNotice='Allow BuildPlay to share this and future Build conversations and attachments with OpenAI to build games, investigate reports and respond?';

// Unified Build includes feedback, so the former game-only permission cannot cover it.
export const agentKey=(base:string,id:string)=>'buildplay.ai.personal.openai.v1.'+JSON.stringify([base,id]);
const buildKey=(base:string,id:string)=>'buildplay.ai.build.openai.v1.'+JSON.stringify([base,id]);

export function useBuildConsent(base:string,id?:string){
  const key=id?buildKey(base,id):null;
  const [review,setReview]=useState<string|null>(null);
  const authorize=async(approved:boolean)=>{
    if(!key)return false;
    if(approved&&review===key){
      setReview(null);
      // If storage is unavailable the approval still covers this send.
      await setItem(key,'allowed').catch(()=>{});
      return true;
    }
    // Recheck on send so withdrawal in Account or another tab takes effect.
    const saved=await getItem(key).catch(()=>null);
    if(saved==='allowed')return true;
    setReview(key);
    return false;
  };
  const dialog=(busy:boolean,confirm:()=>Promise<void>)=>key&&review===key?
    <AIConfirmation busy={busy} cancel={()=>setReview(null)} confirm={confirm}/>:null;
  return {authorize,dialog};
}

export function BuildSharingSettings({base,id,agent=false}:{base:string;id:string;agent?:boolean}){
  const key=agent?agentKey(base,id):buildKey(base,id);
  const [allowed,setAllowed]=useState(false);
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    let current=true;
    void getItem(key).then(value=>{if(current)setAllowed(value==='allowed');},
      ()=>{if(current)setFailed(true);});
    return ()=>{current=false;};
  },[key]);
  if(!allowed&&!failed)return null;
  return <View style={{gap:8}}>
    {allowed&&<Copy small>{copyText(agent?'You allowed your personal agent to share requests and player context with OpenAI on this device.':'You allowed BuildPlay to share Build conversations and attachments with OpenAI on this device.')}</Copy>}
    {failed&&<Notice error>{copyText('Could not access AI preferences. Please try again.')}</Notice>}
    <Button compact secondary onPress={async()=>{
      try{await removeItem(key);setAllowed(false);setFailed(false);}
      catch{setFailed(true);}
    }}>{copyText('Ask again next time')}</Button>
  </View>;
}

export function AIConfirmation({inline=false,cancel,confirm,busy}:{
  inline?:boolean;cancel:()=>void;confirm:()=>Promise<void>;busy:boolean;
}){
  const content=<>
    <Copy>{copyText(inline?reportNotice:feedbackNotice)}</Copy>
    {!inline&&<Copy small>{copyText('This applies to your account on this device. You can change it in Account.')}</Copy>}
    <Row>
      <Button secondary disabled={busy} onPress={cancel}>{copyText('Cancel')}</Button>
      <Button disabled={busy} onPress={confirm}>{copyText('Allow and send')}</Button>
    </Row>
  </>;
  return inline?<View style={{gap:12}}>{content}</View>
    :<Dialog visible title={copyText('Share with OpenAI?')} onClose={busy?undefined:cancel}>{content}</Dialog>;
}
