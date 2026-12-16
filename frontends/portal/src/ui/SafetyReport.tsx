import React,{useState} from 'react';
import {Linking,View} from 'react-native';
import {copyText} from '../platform/i18n';
import {Button,Copy,Dialog,Notice} from './components';
import {useApp} from './context';

const categories=[
  ['harassment','Harassment'],
  ['child-safety','Child safety'],
  ['inappropriate-content','Inappropriate content'],
  ['other','Other'],
] as const;

export function SafetyReport({reference,player}:{reference:string;player?:string}){
  const {p,run}=useApp();
  const [open,setOpen]=useState(false),[busy,setBusy]=useState(false);
  const [result,setResult]=useState<'sent'|'failed'|null>(null);
  const label=copyText('Report abuse');
  const submit=async(category:string)=>{
    if(busy)return;
    setBusy(true);
    try{
      await p.actions.request('POST','/users/me/safety-reports',{kind:player?'chat':'builder',reference,player,category});
      setResult('sent');
    }catch{setResult('failed');}
    finally{setBusy(false);}
  };
  return <>
    <Button compact secondary onPress={()=>{setResult(null);setOpen(true);}}>{label}</Button>
    {open&&<Dialog visible title={label} onClose={()=>setOpen(false)}>
      {result==='sent'?<Notice>{copyText('Report queued for review.')}</Notice>:<View style={{gap:8}}>
        <Copy>{copyText('Choose a reason to send the report. It includes account and conversation IDs. No messages or files are attached.')}</Copy>
        {categories.map(([key,title])=><Button key={key} secondary disabled={busy} onPress={()=>submit(key)}>{copyText(title)}</Button>)}
        {result==='failed'&&<Notice error>{copyText('Report could not be sent. Please email support.')}</Notice>}
      </View>}
      <Button compact secondary onPress={()=>run(()=>Linking.openURL('mailto:admin@buildplay.fun'))}>admin@buildplay.fun</Button>
    </Dialog>}
  </>;
}
