import React,{useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {AppState,Image,Pressable,View} from 'react-native';
import {PortalApi} from '../core/api';
import {portalBugReports} from '../core/bug-report-outbox';
import {requestId} from '../core/random-id';
import {notificationTarget} from '../core/notifications';
import type {InAppNotification} from '../core/types';
import {copyText} from '../platform/i18n';
import {Button,Card,Copy,Field,Notice,Row,Title,colors} from './components';
import {useApp} from './context';
import {useReadNotifications} from './useReadNotifications';

type Summary={id:string;title:string;created_at:string;updated_at:string;state:string};
type Turn={id?:string;at:string;role:string;state:string;text:string;analysis?:string;reproduced?:boolean};
type Detail=Summary&{text:string;screenshot:string|null;milestones:Turn[]};
type Index={trusted:boolean;owner:boolean;items:Summary[]};
type Proposal=Summary&{proposal:string};
const states:Record<string,string>={open:'Open',handling:'In progress',investigating:'Investigating',pending:'In progress',
  escalated:'Awaiting approval',pending_owner:'Awaiting approval',pending_user:'Awaiting your reply',
  pending_verification:'Awaiting live verification',verified:'Fixed and verified',handled:'Closed',closed:'Closed',
  acknowledged:'Acknowledged',approved:'Approved',declined:'Declined'};
const label=(state:string)=>copyText(states[state]||state);
const date=(at:string)=>new Date(at).toLocaleString();
const problem=(e:unknown)=>e instanceof Error?e.message:String(e);

export function Feedback({selected,onSelect,readable}:{selected:string;onSelect:(id:string)=>void;readable:boolean}){
  const {p,openAccount}=useApp();
  const api=useMemo(()=>new PortalApi(p.baseUrl,()=>p.locale),[p.baseUrl,p.locale]);
  const [index,setIndex]=useState<Index|null>(null),[proposals,setProposals]=useState<Proposal[]>([]);
  const [draft,setDraft]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [refresh,setRefresh]=useState(0);
  const feedbackSnapshot=p.notifications.filter(item=>item.event==='feedback').map(item=>item.id).join(',');
  const listedReports=useMemo(()=>new Set(index?.items.map(item=>item.id)),[index]);
  const listedNotification=useCallback((item:InAppNotification)=>{
    const target=notificationTarget(item.url,p.baseUrl);
    return item.event==='feedback'&&target?.kind==='feedback'&&listedReports.has(target.id);
  },[listedReports,p.baseUrl]);
  useReadNotifications(p,readable&&!selected&&index?listedNotification:null);
  const submitting=useRef(false);
  const active=useRef(true);
  useEffect(()=>{active.current=true;return ()=>{active.current=false;};},[]);
  useEffect(()=>{
    if(!p.account||selected)return;
    let live=true,timer:ReturnType<typeof setTimeout>;
    let watchOpen=false;
    const load=async(initial=false)=>{
      if(!initial&&AppState.currentState==='background'){
        timer=setTimeout(load,10000);
        return;
      }
      try{
        const data=await api.request<Index>('GET','/me/feedback',undefined,p.account);
        if(!live)return;
        setIndex(data);
        watchOpen=data.items.some(item=>item.state==='open'||item.state==='investigating');
        if(initial&&data.owner){
          const pending=await api.request<{items:Proposal[]}>('GET','/me/feedback-approvals',undefined,p.account);
          if(live)setProposals(pending.items);
        }
      }catch(e){if(live)setError(problem(e));}
      if(live&&watchOpen)timer=setTimeout(load,10000);
    };
    void load(true);return ()=>{live=false;clearTimeout(timer);};
  },[api,p.account?.id,refresh,selected,feedbackSnapshot]);
  const submit=async()=>{
    if(submitting.current)return;
    submitting.current=true;setBusy(true);setError('');
    try{
      const receipt=await portalBugReports(p.baseUrl,p.account,p.locale).submit({text:draft.trim(),screenshot:null,diagnostics:{}});
      if(!active.current)return;
      setDraft('');setRefresh(v=>v+1);
      if(receipt?.id)onSelect(receipt.id);
      else setNotice(copyText('Report saved on this device. It will send when you reconnect.'));
    }catch(e){if(active.current)setError(problem(e));}finally{submitting.current=false;if(active.current)setBusy(false);}
  };
  const decide=async(item:Proposal,decision:string)=>{
    if(submitting.current)return;
    submitting.current=true;setBusy(true);setError('');
    try{await api.request('POST','/me/feedback-approvals/'+item.id,{decision,version:item.updated_at},p.account);}
    catch(e){if(active.current)setError(problem(e));}
    finally{submitting.current=false;if(active.current){setBusy(false);setRefresh(v=>v+1);}}
  };
  if(!p.account)return <Card><Title>{copyText('Feedback')}</Title><Copy>{copyText('Sign in to start a feedback conversation and see your reports.')}</Copy><Button onPress={openAccount}>{copyText('Log in')}</Button></Card>;
  if(selected)return <Thread key={selected} id={selected} api={api} readable={readable} back={()=>onSelect('')}/>;
  return <View style={{gap:16,width:'100%',maxWidth:800,alignSelf:'center'}}>
    <Title>{copyText('Feedback')}</Title>
    <Copy muted>{copyText('Report a bug, suggest a game, or tell us what would make BuildPlay better.')}</Copy>
    {index&&!index.trusted&&<Copy small muted>{copyText('Community feedback is reviewed daily.')}</Copy>}
    {index?.trusted&&<Card style={{borderLeftWidth:3,borderLeftColor:colors.accent}}>
      <Copy style={{fontWeight:'700'}}>{copyText('Trusted reporter')}</Copy>
      <Copy>{copyText('Your feedback can authorize significant changes to BuildPlay. Please use that responsibility carefully.')}</Copy>
    </Card>}
    <Field label={copyText('New feedback')} multiline style={{minHeight:150}} maxLength={10000} value={draft} editable={!busy} onChangeText={setDraft}/>
    <Row><Button onPress={submit} busy={busy} disabled={busy||draft.trim().length<5}>{copyText('Submit feedback')}</Button></Row>
    {!!error&&<Notice error>{error}</Notice>}{!!notice&&<Notice>{notice}</Notice>}
    {proposals.length>0&&<><Title small>{copyText('Awaiting your approval')}</Title>{proposals.map(item=><Card key={item.id}>
      <Copy>{item.proposal}</Copy><Row><Button compact disabled={busy} onPress={()=>decide(item,'approved')}>{copyText('Approve')}</Button>
      <Button compact secondary disabled={busy} onPress={()=>decide(item,'declined')}>{copyText('Decline')}</Button></Row></Card>)}</>}
    <Title small>{copyText('Your conversations')}</Title>
    {!index?<Copy muted>{copyText('Loading…')}</Copy>:index.items.length===0?<Copy muted>{copyText('No feedback yet.')}</Copy>:index.items.map(item=>
      <Pressable key={item.id} accessibilityRole="button" onPress={()=>onSelect(item.id)}>
        <Card><Copy numberOfLines={2} style={{fontWeight:'700'}}>{item.title}</Copy><Copy small muted>{label(item.state)} · {date(item.created_at)}</Copy></Card>
      </Pressable>)}
  </View>;
}

function Thread({id,api,back,readable}:{id:string;api:PortalApi;back:()=>void;readable:boolean}){
  const {p}=useApp();
  const [detail,setDetail]=useState<Detail|null>(null),[events,setEvents]=useState<Turn[]>([]);
  const [draft,setDraft]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[refresh,setRefresh]=useState(0);
  const [state,setState]=useState('');
  const threadNotification=useCallback((item:InAppNotification)=>{
    const target=notificationTarget(item.url,p.baseUrl);
    return item.event==='feedback'&&target?.kind==='feedback'&&target.id===id;
  },[id,p.baseUrl]);
  useReadNotifications(p,readable&&detail&&state?threadNotification:null);
  const attempt=useRef({text:'',id:''}),sending=useRef(false),offset=useRef(0);
  const path='/me/feedback/'+encodeURIComponent(id);
  useEffect(()=>{
    let live=true;
    api.request<Detail>('GET',path,undefined,p.account).then(data=>{if(live)setDetail(data);}).catch(e=>{if(live)setError(problem(e));});
    return ()=>{live=false;};
  },[api,path,p.account?.id]);
  useEffect(()=>{
    if(!detail)return;
    let live=true,timer:ReturnType<typeof setTimeout>;
    const load=async()=>{
      try{
        do{
          const page=await api.request<{items:Turn[];total:number;state:string}>('GET',path+'/events?after='+offset.current,undefined,p.account);
          if(!live)return;
          setState(page.state);
          offset.current+=page.items.length;
          if(page.items.length)setEvents(previous=>[...previous,...page.items]);
          if(!page.items.length||offset.current>=page.total)break;
        }while(live);
      }catch(e){if(live)setError(problem(e));}
      if(live)timer=setTimeout(load,3000);
    };
    void load();return ()=>{live=false;clearTimeout(timer);};
  },[api,path,p.account?.id,detail,refresh]);
  const reply=async()=>{
    if(sending.current)return;
    sending.current=true;setBusy(true);setError('');
    if(attempt.current.text!==draft)attempt.current={text:draft,id:requestId()};
    try{
      await api.request('POST',path+'/messages',attempt.current,p.account);
      setDraft('');attempt.current={text:'',id:''};setRefresh(v=>v+1);
    }catch(e){setError(problem(e));}finally{sending.current=false;setBusy(false);}
  };
  const history=[...(detail?.milestones||[]),...events].sort((a,b)=>Date.parse(a.at)-Date.parse(b.at));
  return <View style={{gap:14,width:'100%',maxWidth:800,alignSelf:'center'}}>
    <Row><Button secondary compact onPress={back}>{copyText('All feedback')}</Button></Row>
    {!!error&&<Notice error>{error}</Notice>}
    {detail?<><Title>{copyText('Feedback conversation')}</Title><Copy muted>{label(state||detail.state)}</Copy>
      <Card><Copy small muted>{copyText('You')} · {date(detail.created_at)} · {label('open')}</Copy>
      <Copy selectable>{detail.text}</Copy>
      {detail.screenshot&&<Image source={{uri:detail.screenshot}} accessibilityLabel={copyText('Submitted screenshot')} resizeMode="contain" style={{width:'100%',height:240}}/>}</Card>
      {history.map((item,i)=><Card key={item.id||'history-'+i} style={{borderLeftColor:item.role==='reporter'?colors.border:colors.accent,borderLeftWidth:3}}>
        <Copy small muted>{item.role==='reporter'?copyText('You'):copyText('BuildPlay')} · {date(item.at)}</Copy>
        <Copy style={{fontWeight:'700'}}>{label(item.state)}{item.reproduced?' · '+copyText('Reproduced'):''}</Copy>
        {!!item.analysis&&<Copy selectable>{item.analysis}</Copy>}
        {!!item.text&&<Copy selectable>{item.text}</Copy>}</Card>)}
      <Field label={copyText('Reply to this report')} multiline value={draft} maxLength={4000} editable={!busy} onChangeText={setDraft}/>
      <Row><Button disabled={busy||!draft.trim()} busy={busy} onPress={reply}>{copyText('Send reply')}</Button></Row></>:!error&&<Copy muted>{copyText('Loading…')}</Copy>}
  </View>;
}
