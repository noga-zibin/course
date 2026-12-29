import React,{useCallback,useEffect,useRef,useState} from 'react';
import {View} from 'react-native';
import type {Account} from '../core/types';
import {accountConsents,automaticChoice,changeAutomaticChoice,observeAutomaticChoice,reportScope,type Choices} from '../core/bug-report-outbox';
import {copyText} from '../platform/i18n';
import {Button,Copy,Dialog,Notice,Row,Title} from './components';

type Request={scope:string;resolve:(answer:boolean|null)=>void};
export function useAutomaticPrompt(scope:string,signedIn=false){
  const [request,setRequest]=useState<Request|null>(null);
  const pending=useRef<Request|null>(null);
  useEffect(()=>{
    setRequest(previous=>previous?.scope===scope?previous:null);
    return ()=>{pending.current?.resolve(null);pending.current=null;};
  },[scope]);
  const askForReports=useCallback(()=>new Promise<boolean|null>(resolve=>{
    pending.current={scope,resolve};
    setRequest(pending.current);
  }),[scope]);
  const answer=(allow:boolean)=>{
    if(request!==pending.current)return;
    pending.current=null;
    setRequest(null);
    request?.resolve(allow);
  };
  const reportPrompt=request?.scope===scope&&
    <Dialog visible title={copyText('Send automatic error reports?')} onClose={()=>answer(false)}>
      <Copy>{copyText('An error occurred. Allow BuildPlay to share this and future technical reports with OpenAI for debugging? Reports include error details and your account ID when signed in. They exclude screenshots, chats and contacts.')}</Copy>
      <Copy small>{copyText(signedIn?'This applies across devices. You can change it in Account.':'Your choice applies on this device. Change it in Account.')}</Copy>
      <Row>
        <Button secondary onPress={()=>answer(false)}>{copyText('Don’t send')}</Button>
        <Button onPress={()=>answer(true)}>{copyText('Allow automatic reports')}</Button>
      </Row>
    </Dialog>;
  return {askForReports,reportPrompt};
}

export function AutomaticSettings({base,account}:{base:string;account:Account|null}){
  return useAutomaticSettings(base,account);
}

export function useAutomaticSettings(base:string,account:Account|null,shared?:Choices){
  const id=account?.id,client=accountConsents(base,account);
  const scope=reportScope(base,id);
  // Account already reads all preferences together. A change made while
  // that request is in flight takes precedence over its snapshot.
  const [local,setChoice]=useState<{scope:string;allowed:boolean}|null>(null);
  const choice=local?.scope===scope?local:shared?.automatic?{scope,allowed:shared.automatic.startsWith('allow:')}:null;
  const standalone=shared===undefined;
  const [failed,setFailed]=useState(false);
  const [retry,setRetry]=useState(0);
  useEffect(()=>{
    let active=true;
    const unsubscribe=observeAutomaticChoice((changed,allowed)=>{
      if(changed!==scope)return;
      active=false; // Ignore an older storage read that is still pending.
      setFailed(false);
      setChoice({scope,allowed});
    });
    if(standalone)void automaticChoice(scope,client).then(allowed=>{
      if(!active)return;
      setFailed(false);
      if(allowed!==null)setChoice({scope,allowed});
    }).catch(()=>{if(active)setFailed(true);});
    return ()=>{active=false;unsubscribe();};
  },[scope,standalone,retry]);
  if(!choice)return failed&&standalone?<View style={{gap:8}}>
    <Notice error>{copyText('Could not access AI preferences. Please try again.')}</Notice>
    <Button compact secondary onPress={()=>{setFailed(false);setRetry(n=>n+1);}}>{copyText('Try again')}</Button>
  </View>:null;
  return <View style={{gap:8}}>
    <Title small>{copyText('Automatic error reports')}</Title>
    <Copy small>{copyText('Share technical errors with OpenAI for debugging. Turning this off also clears queued automatic reports.')}</Copy>
    {failed&&<Notice error>{copyText('Could not access AI preferences. Please try again.')}</Notice>}
    <Button compact secondary onPress={async()=>{
      try{
        await changeAutomaticChoice(scope,!choice.allowed,client);
        setFailed(false);
      }catch{setFailed(true);}
    }}>{copyText(choice.allowed?'Turn off automatic reports':'Allow automatic reports')}</Button>
  </View>;
}
