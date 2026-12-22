import React,{useState} from 'react';
import {View} from 'react-native';
import {copyText} from '../platform/i18n';
import {Button,Copy,Notice} from './components';

type Report={kind:'agent';reference:string;category:'inappropriate-content'};

export function ReplyReport({reference,send}:{reference:string;send:(body:Report)=>Promise<unknown>}){
  const [stage,setStage]=useState<'closed'|'confirm'|'sending'|'sent'|'failed'>('closed');
  if(stage==='closed')return <Button compact secondary onPress={()=>setStage('confirm')}>
    {copyText('Report this reply')}
  </Button>;
  if(stage==='sent')return <Notice>{copyText('Report queued for review.')}</Notice>;
  const busy=stage==='sending';
  return <View style={{gap:8}}>
    <Copy small>{copyText('Send this reply and your account ID to the safety team? Your other messages and files stay private.')}</Copy>
    {stage==='failed'&&<Notice error>{copyText('Delivery could not be confirmed. Try again.')}</Notice>}
    <Button compact disabled={busy} onPress={async()=>{
      if(busy)return;
      setStage('sending');
      try{
        await send({kind:'agent',reference,category:'inappropriate-content'});
        setStage('sent');
      }catch{setStage('failed');}
    }}>{copyText('Send report')}</Button>
    <Button compact secondary disabled={busy} onPress={()=>setStage('closed')}>{copyText('Cancel')}</Button>
  </View>;
}
