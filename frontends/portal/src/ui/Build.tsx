import {live as updates} from '../core/live';
import {PageBoundary,Progressive} from './PagedScrollView';
import {SafetyReport} from './SafetyReport';
import {useBuildConsent} from './AIConsent';
import {AgentAttachmentButton,AgentAttachmentDrafts,AgentAttachmentHistory,useAgentAttachments,type AttachmentInfo} from './AgentAttachments';
import {ThreadLayout} from './ThreadLayout';
import {chatBubble,useChatDays} from './ChatTranscript';
import React,{useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {AppState,Image,Linking,Platform,Pressable,Text,View} from 'react-native';
import {ApiError,PortalApi} from '../core/api';
import {portalBugReports} from '../core/bug-report-outbox';
import {OAUTH_PROVIDER_LABELS} from '../core/feature-bundle';
import {requestId} from '../core/random-id';
import {notificationTarget} from '../core/notifications';
import {gamePath} from '../core/links';
import type {InAppNotification} from '../core/types';
import {copyText} from '../platform/i18n';
import {Button,Card,Copy,Dialog,Field,Notice,Row,Title,colors} from './components';
import {text,useApp} from './context';
import {useReadNotifications} from './useReadNotifications';
import {formatActivityTimestamp} from './activity-timestamp';

const stages: Record<string, string> = {
  queued: 'Waiting to start',
  checking_catalog: 'Checking the game catalog',
  awaiting_reply: 'Waiting for your reply',
  answered: 'Builder replied',
  designing: 'Building the game',
  refining: 'Making changes after validation',
  validating: 'Validating the game package',
  server_checks: 'Checking the game rules',
  play_tests: 'Running automated play tests',
  publishing: 'Publishing the game',
  updating: 'Updating the game',
  ready: 'Ready to play',
  failed: 'Build interrupted',
  too_long: 'Conversation ended',
  proposal: 'In progress',
  approval: 'Awaiting approval',
};
type GameLink = {id: string; name: string; game_code?: string};
type OpenGame = (id: string, code?: string) => void;
const stageLabel = (stage: string) => copyText(stages[stage] || 'Waiting to start');
function PlayLink({game, onGame}: {game: GameLink; onGame: OpenGame}) {
  const style = {color: colors.accent, textDecorationLine: 'underline' as const, fontSize: 16};
  if (Platform.OS === 'web') return <a href={gamePath(game.game_code||game.id)}
    style={style} onClick={event => {
      if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      onGame(game.id,game.game_code);
    }}>{game.name}</a>;
  return <Pressable accessibilityRole="link" onPress={() => onGame(game.id,game.game_code)}>
    <Text style={style}>{game.name}</Text>
  </Pressable>;
}

type Progress={game_id?:string;game_code?:string;game_name?:string;build_stage?:string;too_long?:boolean};
type Summary=Progress&{id:string;title:string;created_at:string;updated_at:string;state:string;verification_requested?:boolean};
type Turn={links?:GameLink[];id?:string;at:string;role:string;state:string;text:string;attachments?:AttachmentInfo[];analysis?:string;reproduced?:boolean};
type Detail=Summary&{turn_count?:number;text:string;screenshot:string|null;attachments?:AttachmentInfo[];milestones:Turn[]};
type Index={items:Summary[];next_cursor?:string|null};
type HistoryIndex=Index&{expanded?:boolean;olderError?:string};
type Login={kind:string;display_name?:string;username?:string;login?:string;phone?:string;emails?:string[]};
type Requester={id:string;display_name:string;user_code:string;locale:string;created_at:string;email:string;logins:Login[]};
type Proposal=Summary&{proposal:string;requested_at:string;requester?:Requester|null;draft_name?:string|null};
type Decision='approved'|'declined';
const approvalPath='/me/feedback-approvals';
const approvalRoute=(id:string)=>'/portal#approvals='+encodeURIComponent(id);
const states:Record<string,string>={open:'Open',handling:'In progress',investigating:'Investigating',pending:'In progress',
  escalated:'Awaiting approval',pending_owner:'Awaiting approval',pending_user:'Awaiting your reply',
  pending_verification:'Awaiting live verification',verified:'Fixed and verified',handled:'Closed',closed:'Closed',
  acknowledged:'Acknowledged',approved:'Approved',declined:'Declined'};
const label=(state:string)=>copyText(states[state]||state);
const problem=(e:unknown)=>e instanceof Error?e.message:String(e);

function conversationGroups(items:Summary[]){
  const groups:{title:string;rows:Summary[]}[]=[
    {title:'Needs your attention',rows:[]},
    {title:'In progress',rows:[]},
    {title:'Fixed, awaiting verification',rows:[]},
    {title:'Resolved',rows:[]},
  ];
  const [attention,progress,verification,resolved]=groups;
  for(const item of items){
    const finished=['verified','handled','closed','acknowledged','declined'].includes(item.state);
    if(item.state==='pending_verification'||item.verification_requested)verification.rows.push(item);
    else if(item.state==='pending_user')attention.rows.push(item);
    else if(finished)resolved.rows.push(item);
    else progress.rows.push(item);
  }
  for(const group of groups)group.rows.sort((a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at)||b.id.localeCompare(a.id));
  return groups;
}

export function Build({selected,onSelect,readable,onGame}:{onGame:OpenGame;selected:string;onSelect:(id:string)=>void;readable:boolean}){
  const {p,openAccount}=useApp();
  const api=useMemo(()=>new PortalApi(p.baseUrl,()=>p.locale),[p.baseUrl,p.locale]);
  const [index,setIndex]=useState<HistoryIndex|null>(null);
  const [historyError,setHistoryError]=useState('');
  const loadNext=useRef<()=>Promise<void>>(async()=>{});
  const cursor=index?.next_cursor;
  const currentIndex=useRef(index);currentIndex.current=index;
  const [draft,setDraft]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [refresh,setRefresh]=useState(0);
  const [deleting,setDeleting]=useState<Summary|null>(null);
  const remove=async()=>{
    if(!deleting||busy)return;
    setBusy(true);
    try{
      await api.request('DELETE','/me/feedback/'+encodeURIComponent(deleting.id),undefined,p.account);
      setIndex(current=>current&&{...current,items:current.items.filter(item=>item.id!==deleting.id)});
      void p.actions.refreshNotifications().catch(()=>{});
      setRefresh(v=>v+1);
    }catch(e){setError(problem(e));}
    finally{setBusy(false);setDeleting(null);}
  };
  const feedbackSnapshot=p.notifications.filter(item=>item.event==='feedback').map(item=>item.id).join(',');
  const listedReports=useMemo(()=>new Set(index?.items.map(item=>item.id)),[index]);
  const listedNotification=useCallback((item:InAppNotification)=>{
    const target=notificationTarget(item.url,p.baseUrl);
    return item.event==='feedback'&&target?.kind==='feedback'&&listedReports.has(target.id);
  },[listedReports,p.baseUrl]);
  useReadNotifications(p,readable&&!selected&&index?listedNotification:null);
  const attachments=useAgentAttachments();
  const initialAttempt=useRef({key:'',id:''});
  const submitting=useRef(false);
  const consent=useBuildConsent(p.baseUrl,p.account);
  const active=useRef(true);
  useEffect(()=>{active.current=true;return ()=>{active.current=false;};},[]);
  useEffect(()=>{
    if(!p.account||selected)return;
    let live=true;
    let watchOpen=false,fetching=false;
    const path='/me/feedback?limit=8';
    loadNext.current=async()=>{
      const cursor=currentIndex.current?.next_cursor;
      if(!live||fetching||!cursor)return;
      fetching=true;
      try{
        const data=await api.request<Index>('GET',path+'&cursor='+encodeURIComponent(cursor),undefined,p.account);
        if(!live)return;
        if(data.next_cursor===cursor)throw new Error('Invalid feedback cursor');
        setIndex(current=>{
          if(current?.next_cursor!==cursor)return current;
          const items=new Map(current.items.map(row=>[row.id,row]));
          for(const row of data.items)items.set(row.id,row);
          return {...data,items:[...items.values()],expanded:true};
        });
      }catch(e){
        if(live)setIndex(current=>current?.next_cursor===cursor?{...current,olderError:problem(e)}:current);
      }
      finally{fetching=false;}
    };
    const load=async()=>{
      if(AppState.currentState==='background')return;
      try{
        const data=await api.request<Index>('GET',path,undefined,p.account);
        if(!live)return;
        setIndex(current=>{
          // Refreshing the newest conversations does not retry a failed
          // older page. Keep its recovery action with the same cursor.
          if(!current?.expanded||!data.next_cursor){
            return current?.olderError&&current.next_cursor===data.next_cursor
              ?{...data,olderError:current.olderError}:data;
          }
          const head=new Set(data.items.map(row=>row.id));
          return {...current,items:[...data.items,...current.items.filter(row=>!head.has(row.id))]};
        });
        setHistoryError('');
        watchOpen=data.items.some(item=>item.state==='open'||item.state==='investigating');
      }catch(e){if(live)setHistoryError(problem(e));}
    };
    const stop=updates.poll(['build'],load,()=>watchOpen?10000:30000);
    return ()=>{live=false;stop();};
  },[api,p.account?.id,refresh,selected,feedbackSnapshot]);
  const submit=async(approved=false)=>{
    if(submitting.current)return;
    submitting.current=true;setBusy(true);setError('');setNotice('');
    try{
      if(!await consent.authorize(approved))return;
      const text=draft.trim()||copyText('Please review the attached files.');
      const files=await attachments.read();
      const body={text,screenshot:null,diagnostics:{},...(text.length<5?{build:true}:{})};
      const key=JSON.stringify([text,attachments.items.map(item=>item.id)]);
      if(initialAttempt.current.key!==key)initialAttempt.current={key,id:requestId()};
      const receipt=files.length
        ?await api.request<{id:string}>('POST','/bug-reports',{...body,attachments:files},p.account,initialAttempt.current.id)
        :await portalBugReports(p.baseUrl,p.account,p.locale).submit(body);
      if(!active.current)return;
      setDraft('');attachments.clear();initialAttempt.current={key:'',id:''};setRefresh(v=>v+1);
      if(receipt?.id)onSelect(receipt.id);
      else setNotice(copyText('Message queued.'));
    }catch(e){if(active.current)setError(problem(e));}finally{submitting.current=false;if(active.current)setBusy(false);}
  };
  if(!p.account)return <Card><Copy>{copyText('Log in to start a conversation and see your previous requests.')}</Copy><Button onPress={openAccount}>{copyText('Log in')}</Button></Card>;
  const removed=()=>{
    setIndex(current=>current&&{...current,items:current.items.filter(item=>item.id!==selected)});
    onSelect('');
  };
  if(selected)return <Thread onNew={onSelect} onGame={onGame} onRemoved={removed} key={selected} id={selected} api={api} readable={readable} back={()=>onSelect('')}/>;
  return <View style={{gap:16}}>
    <Field label={copyText('What game do you want to make?')}
      placeholder={copyText('Make a two-player game where we race to collect five stars.')}
      hint={copyText('The builder may ask questions. Your finished game can become public.')} multiline style={{minHeight:150}} maxLength={10000} value={draft} editable={!busy} onChangeText={text=>{setNotice('');setDraft(text);}}/>
    <AgentAttachmentDrafts draft={attachments} disabled={busy}/>
    <Row>
      <AgentAttachmentButton draft={attachments} disabled={busy}/>
      {consent.dialog(busy,()=>submit(true))}
      <Button onPress={()=>submit()} busy={busy} disabled={busy||(!draft.trim()&&!attachments.items.length)}>{copyText('Start conversation')}</Button>
    </Row>
    {!!error&&<Notice error>{error}</Notice>}{!!notice&&<Notice>{notice}</Notice>}
    <Copy small muted>{copyText('You can also ask for changes to a game or suggest improvements to BuildPlay.')}</Copy>
    {!!historyError&&<View style={{gap:8}}>
      <Notice error>{historyError}</Notice>
      <Button secondary onPress={()=>setRefresh(v=>v+1)}>{copyText('Try again')}</Button>
    </View>}
    {!index?(historyError?null:<Copy muted>{copyText('Loading…')}</Copy>):!index.items.length?<Copy muted>{copyText('No conversations yet.')}</Copy>:
      conversationGroups(index.items).filter(group=>group.rows.length).map(group=>
        <View key={group.title} style={{gap:10}}><Title small>{copyText(group.title)}</Title>
          {group.rows.map(item=><Card key={item.id}>
            <Pressable accessibilityRole="button" onPress={()=>onSelect(item.id)}>
              <Copy numberOfLines={2} style={{fontWeight:'700'}}>{item.title}</Copy><Copy small muted>{item.verification_requested?copyText('Your verification requested'):label(item.state)} · {formatActivityTimestamp(item.created_at,p.locale)}</Copy>
            </Pressable>
            {item.game_id&&<PlayLink game={{id:item.game_id,game_code:item.game_code,name:copyText('Play {v0}',{v0:item.game_name||item.title})}} onGame={onGame}/>}
            <Row><Button secondary compact label={copyText('Delete conversation: {v0}',{v0:item.title})} onPress={()=>setDeleting(item)}>{copyText('Delete conversation')}</Button></Row>
          </Card>)}
        </View>)}
    {cursor&&<PageBoundary key={cursor} load={()=>loadNext.current()}>
      {!!index?.olderError&&<View style={{gap:8}}>
        <Notice error>{index.olderError}</Notice>
        <Button secondary onPress={()=>loadNext.current()}>{copyText('Try again')}</Button>
      </View>}
    </PageBoundary>}
    {deleting&&<Dialog visible title={copyText('Delete conversation?')} onClose={()=>{if(!busy)setDeleting(null);}}>
      <Copy>{deleting.title}</Copy><Copy>{copyText('Any game already published from this conversation will stay available.')}</Copy>
      <Row><Button secondary disabled={busy} onPress={()=>setDeleting(null)}>{copyText('Cancel')}</Button>
        <Button danger busy={busy} onPress={remove}>{copyText('Delete conversation')}</Button></Row>
    </Dialog>}
  </View>;
}

function ApprovalActions({proposal,busy,onDecide}:{proposal:Proposal;busy:boolean;onDecide:(item:Proposal,decision:Decision)=>void}){
  return <><Copy selectable>{proposal.proposal}</Copy><Row>
    <Button compact disabled={busy} onPress={()=>onDecide(proposal,'approved')}>{copyText('Approve')}</Button>
    <Button compact secondary disabled={busy} onPress={()=>onDecide(proposal,'declined')}>{copyText('Decline')}</Button>
  </Row></>;
}

function Contact({value,phone=false}:{value:string;phone?:boolean}){
  const uri=phone?'tel:'+value:'mailto:'+encodeURIComponent(value).replace('%40','@');
  const style={color:colors.blue,textDecorationLine:'underline' as const};
  if(Platform.OS==='web')return <a href={uri} style={{...style,overflowWrap:'anywhere'}}>{value}</a>;
  return <Text selectable accessibilityRole="link" style={style}
    onPress={()=>void Linking.openURL(uri).catch(()=>{})}>{value}</Text>;
}

function RequesterDetails({user}:{user:Requester}){
  const {p}=useApp();
  const labels:Record<string,string>={...OAUTH_PROVIDER_LABELS,google:'Google',email:copyText('Email'),phone:copyText('Phone number')};
  const extraEmail=user.email&&!user.logins.some(login=>login.emails?.includes(user.email));
  return <View style={{gap:4}}>
    <Copy selectable style={{fontWeight:'700'}}>{user.display_name}</Copy>
    <Copy small muted>{user.logins.length?copyText('Verified logins'):text(p,'ui.auth.guest','Guest')}</Copy>
    {user.logins.map((login,index)=>{
      const values=[login.display_name,login.username||login.login].filter(Boolean);
      return <View key={index} style={{gap:2}}>
        <Copy small selectable>{[labels[login.kind]||login.kind,...values].join(' · ')}</Copy>
        {!!login.phone&&<Contact phone value={login.phone}/>}
        {login.emails?.map(email=><Contact key={email} value={email}/>)}
      </View>;
    })}
    {extraEmail&&<><Copy small>{copyText('Account email')}</Copy><Contact value={user.email}/></>}
    {!!user.user_code&&<Copy small selectable>{copyText('Player code')} · {user.user_code}</Copy>}
    <Copy small muted selectable>{copyText('User ID')} · {user.id}</Copy>
    <Copy small muted>{copyText('Joined')} · {formatActivityTimestamp(user.created_at,p.locale)}{user.locale?' · '+user.locale:''}</Copy>
  </View>;
}

function ApprovalContext({item,onGame,compact=false}:{item:Partial<Proposal>;onGame:OpenGame;compact?:boolean}){
  const [show,setShow]=useState(false);
  const user=item.requester;
  const contact=user?.logins.map(login=>login.phone||login.emails?.[0]).find(Boolean)||user?.email;
  return <View style={{gap:5}}>
    {user?compact?<><Pressable accessibilityRole="button" onPress={()=>setShow(true)}>
      <Copy small numberOfLines={1} style={{color:colors.blue,textDecorationLine:'underline'}}>{copyText('Requested by')} · {user.display_name}</Copy>
    </Pressable>
    {!!contact&&<Text selectable numberOfLines={1} style={{color:colors.text}}>{contact}</Text>}
    <Dialog visible={show} title={copyText('Requester details')} onClose={()=>setShow(false)}>
      <RequesterDetails user={user}/>
    </Dialog></>:<><Copy small muted>{copyText('Requested by')}</Copy><RequesterDetails user={user}/></>
    :item.requester===null&&<Copy small muted>{copyText('Requester unavailable')}</Copy>}
    {item.game_id?<PlayLink game={{id:item.game_id,game_code:item.game_code,name:copyText('Existing game')+' · '+(item.game_name||item.game_id)}} onGame={onGame}/>
      :!!item.draft_name&&<Copy small selectable>{copyText('New game')} · {item.draft_name}</Copy>}
  </View>;
}

export function Approvals({selected,onSelect,onGame}:{selected:string;onSelect:(id:string)=>void;onGame:OpenGame}){
  const {p,openAccount}=useApp();
  const api=useMemo(()=>new PortalApi(p.baseUrl,()=>p.locale),[p.baseUrl,p.locale]);
  const [items,setItems]=useState<Proposal[]|null>(null);
  const [listError,setListError]=useState('');
  const [failure,setFailure]=useState<{id:string;message:string}|null>(null);
  const error=failure?.message??'';
  const [busy,setBusy]=useState(false),[refresh,setRefresh]=useState(0);
  const deciding=useRef(false);
  useEffect(()=>{
    if(!p.account||selected)return;
    let live=true;
    const load=async()=>{
      try{
        const page=await api.request<{items:Proposal[]}>('GET',approvalPath,undefined,p.account);
        // A recovered poll clears its own warning. Keep any failed review
        // decision visible, including the conflict that triggered a refresh.
        if(live){setItems(page.items);setListError('');}
      }catch(e){if(live){setListError(problem(e));if(e instanceof ApiError&&[401,403].includes(e.status))setItems(null);}}
    };
    const stop=updates.poll(['approvals'],load,15000);
    return ()=>{live=false;stop();};
  },[api,p.account?.id,p.account?.password,selected,refresh]);
  const open=(id:string)=>{setFailure(null);onSelect(id);};
  const decide=async(item:Proposal,decision:Decision)=>{
    if(deciding.current)return;
    deciding.current=true;setBusy(true);setFailure(null);
    try{
      await api.request('POST',approvalPath+'/'+encodeURIComponent(item.id),{decision,version:item.updated_at},p.account);
      setItems(items=>items?.filter(row=>row.id!==item.id)??null);
      if(selected===item.id)onSelect('');
    }catch(e){
      if(e instanceof ApiError&&e.status===409&&selected===item.id)onSelect('');
      setFailure({id:item.id,message:problem(e)});
    }finally{
      deciding.current=false;setBusy(false);setRefresh(value=>value+1);
      void p.actions.refreshAttentionCounts().catch(()=>{});
    }
  };

  if(!p.account)return <Card><Button onPress={openAccount}>{copyText('Log in')}</Button></Card>;
  if(selected)return <Thread key={selected} id={selected} api={api} readable={false} onRemoved={()=>onSelect('')}
    back={()=>open('')} onGame={onGame} approval={{busy,error,onDecide:decide}}/>;
  return <View style={{gap:16}}>
    {/* Keep the warning beside the decision, or above the list if a poll removed its card. */}
    {!!error&&!items?.some(item=>item.id===failure?.id)&&<Notice error>{error}</Notice>}
    {!!listError&&listError!==error&&<Notice error>{listError}</Notice>}
    {!items&&!error&&!listError&&<Copy muted>{copyText('Loading…')}</Copy>}
    {items?.length===0&&<Copy muted>{copyText('No feedback awaiting approval.')}</Copy>}
    {items&&<Progressive items={items} size={5} render={item=><Card key={item.id}>
      <Title small>{item.title}</Title>
      <Copy small muted>{formatActivityTimestamp(item.requested_at,p.locale)}</Copy>
      <ApprovalContext item={item} onGame={onGame}/>
      {failure?.id===item.id&&<Notice error>{error}</Notice>}
      <ApprovalActions proposal={item} busy={busy} onDecide={decide}/>
      {Platform.OS==='web'
        ? <a href={approvalRoute(item.id)} style={{color:colors.blue,alignSelf:'flex-start'}}
            onClick={event=>{if(!event.metaKey&&!event.ctrlKey&&!event.shiftKey&&!event.altKey){event.preventDefault();open(item.id);}}}>
            {copyText('View report')}</a>
        : <Pressable accessibilityRole="link" onPress={()=>open(item.id)}>
            <Copy style={{color:colors.blue}}>{copyText('View report')}</Copy>
          </Pressable>}
    </Card>}/>}
  </View>;
}

function Thread({id,api,back,readable,onRemoved,approval,onGame,onNew}:{
  onNew?:(id:string)=>void;
  onGame?:OpenGame;
  id:string;api:PortalApi;back:()=>void;readable:boolean;onRemoved:()=>void;
  approval?:{busy:boolean;error:string;onDecide:(item:Proposal,decision:Decision)=>void};
}){
  const {p}=useApp();
  const [detail,setDetail]=useState<(Detail&Partial<Proposal>)|null>(null),[events,setEvents]=useState<Turn[]>([]);
  const [draft,setDraft]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[refresh,setRefresh]=useState(0);
  const [state,setState]=useState('');
  const [progress,setProgress]=useState<Progress>({});
  const [confirmDelete,setConfirmDelete]=useState(false);
  const consent=useBuildConsent(p.baseUrl,p.account);
  const removed=useRef(onRemoved);removed.current=onRemoved;
  const threadNotification=useCallback((item:InAppNotification)=>{
    const target=notificationTarget(item.url,p.baseUrl);
    return item.event==='feedback'&&target?.kind==='feedback'&&target.id===id;
  },[id,p.baseUrl]);
  useReadNotifications(p,readable&&detail&&state?threadNotification:null);
  const attachments=useAgentAttachments();
  const attempt=useRef({key:'',id:''}),sending=useRef(false),offset=useRef(0);
  const [start,setStart]=useState(0);
  const [earlierError,setEarlierError]=useState('');
  const earlierBusy=useRef(false);
  const earlier=async()=>{
    if(earlierBusy.current||!start)return;
    earlierBusy.current=true;
    try{
      const after=Math.max(0,start-16);
      const page=await api.request<{items:Turn[]}>('GET',path+'/events?after='+after,undefined,p.account);
      setEarlierError('');
      setEvents(previous=>[...page.items.slice(0,start-after),...previous]);
      setStart(after);
    }catch(e){setEarlierError(problem(e));}
    finally{earlierBusy.current=false;}
  };
  const reviewing=Boolean(approval);
  const path=(reviewing?approvalPath:'/me/feedback')+'/'+encodeURIComponent(id);
  useEffect(()=>{
    let live=true;
    api.request<Detail&Partial<Proposal>>('GET',path,undefined,p.account).then(data=>{
      if(!live)return;
      // The events endpoint reads one 16-turn storage page at a time.
      offset.current=Math.max(0,Math.floor(((data.turn_count??0)-1)/16)*16);
      setStart(offset.current);
      setDetail(data);
    }).catch(e=>{if(live)setError(problem(e));});
    return ()=>{live=false;};
  },[api,path,p.account?.id]);
  useEffect(()=>{
    if(!detail)return;
    let live=true;
    const load=async()=>{
      try{
        do{
          const page=await api.request<Progress&{items:Turn[];total:number;state:string}>('GET',path+'/events?after='+offset.current,undefined,p.account);
          if(!live)return;
          setState(page.state);
          setProgress({game_id:page.game_id,game_code:page.game_code,game_name:page.game_name,build_stage:page.build_stage,too_long:page.too_long});
          offset.current+=page.items.length;
          if(page.items.length)setEvents(previous=>[...previous,...page.items]);
          if(!page.items.length||offset.current>=page.total)break;
        }while(live);
      }catch(e){
        if(!live)return;
        if(e instanceof ApiError&&(e.status===404||(reviewing&&[401,403].includes(e.status)))){removed.current();return;}
        setError(problem(e));
      }
    };
    const stop=updates.poll([reviewing?'approvals':'build'],load,3000);
    return ()=>{live=false;stop();};
  },[api,path,p.account?.id,detail,refresh,reviewing]);
  const reply=async(approved=false)=>{
    if(sending.current)return;
    sending.current=true;setBusy(true);setError('');
    try{
      if(!await consent.authorize(approved))return;
      const text=draft.trim()||copyText('Please review the attached files.');
      const key=JSON.stringify([text,attachments.items.map(item=>item.id)]);
      if(attempt.current.key!==key)attempt.current={key,id:requestId()};
      const files=await attachments.read();
      if(ended&&onNew){
        const receipt=await api.request<{id:string}>('POST','/bug-reports',
          {text,screenshot:null,diagnostics:{},build:true,attachments:files},p.account,attempt.current.id);
        onNew(receipt.id);
        return;
      }
      await api.request('POST',path+'/messages',{text,id:attempt.current.id,...(files.length?{attachments:files}:{})},p.account);
      setDraft('');attachments.clear();attempt.current={key:'',id:''};setRefresh(v=>v+1);
    }catch(e){setError(problem(e));}finally{sending.current=false;setBusy(false);}
  };
  const history=[...(detail?.milestones||[]),...events].sort((a,b)=>Date.parse(a.at)-Date.parse(b.at));
  const turns:Turn[]=start?events:detail?[{role:'reporter',at:detail.created_at,text:detail.text,state:'open',attachments:detail.attachments},...history]:[];
  const days=useChatDays(turns.map((item,i)=>({
    item,stamp:Date.parse(item.at),key:!start&&i===0?'initial':item.id||'history-'+(start+i),initial:!start&&i===0,
  })),p.locale,({item,stamp,initial},showTime)=>{
    const reporter=item.role==='reporter';
    const author=reporter?copyText(approval?'Reporter':'You'):copyText('BuildPlay');
    const attachmentId=initial?'initial':item.id;
    return <View style={[chatBubble(reporter),initial&&detail?.screenshot?{width:'86%'}:null]}>
      <Row style={{columnGap:8,rowGap:0,justifyContent:'space-between'}}>
        <Copy small muted>{author}{showTime?' · '+formatActivityTimestamp(stamp,p.locale,{style:'time'}):''}</Copy>
        <Copy small style={{fontWeight:'700'}}>{label(item.state)}{item.reproduced?' · '+copyText('Reproduced'):''}</Copy>
      </Row>
      {!!item.analysis&&<Copy selectable>{item.analysis}</Copy>}
      {!!item.text&&<Copy selectable>{item.text}</Copy>}
      {onGame&&item.links?.map(game=><PlayLink key={game.id} game={game} onGame={onGame}/>)}
      {!!attachmentId&&<AgentAttachmentHistory baseUrl={p.baseUrl} path={path+'/attachments/'+encodeURIComponent(attachmentId)} files={item.attachments}/>}
      {initial&&detail?.screenshot&&<Image source={{uri:detail.screenshot}} accessibilityLabel={copyText('Submitted screenshot')} resizeMode="contain" style={{width:'100%',height:240}}/>}
    </View>;
  },'build-pinned-day');
  const deleteThread=async()=>{
    if(sending.current)return;
    sending.current=true;setBusy(true);setError('');
    try{
      await api.request('DELETE',path,undefined,p.account);
      void p.actions.refreshNotifications().catch(()=>{});
      removed.current();
    }catch(e){setError(problem(e));setConfirmDelete(false);}
    finally{sending.current=false;setBusy(false);}
  };
  const gameId=progress.game_id||detail?.game_id;
  const ended=progress.too_long||detail?.too_long;
  return <ThreadLayout historyStart={events.length?start:0} loadEarlier={earlier} days={days} renderHeader={compact=><View style={{gap:6}}>
    {!compact&&<Row><Button secondary compact onPress={back}>{copyText(approval?'Approvals':'Back to Build')}</Button>
      {detail&&!approval&&<SafetyReport reference={id}/>}</Row>}
    {approval&&detail&&onGame&&<ApprovalContext item={detail} onGame={onGame} compact/>}
    {!approval&&!!gameId&&onGame&&<PlayLink game={{id:gameId,game_code:progress.game_code||detail?.game_code,name:copyText('Play {v0}',{v0:progress.game_name||detail?.game_name||gameId})}} onGame={onGame}/>}
    {detail&&<Copy small muted testID="build-stage" accessibilityLiveRegion="polite">{ended?copyText('Conversation ended'):progress.build_stage?stageLabel(progress.build_stage):label(state||detail.state)}</Copy>}
  </View>} reply={detail&&!approval?{
    label: copyText(ended?'What would you like to do?':'Reply'), sendLabel: copyText(ended?'Start conversation':'Send reply'), value: draft, maxLength: 4000,
    onChangeText: setDraft, onSend: ()=>reply(), busy, attachments,
  }:undefined} overlay={consent.dialog(busy,()=>reply(true))??(confirmDelete&&<Dialog visible title={copyText('Delete conversation?')} onClose={()=>{if(!busy)setConfirmDelete(false);}}>
    <Copy>{copyText('This removes the conversation from Build and asks BuildPlay to stop any work in progress.')}</Copy>
    <Row><Button secondary disabled={busy} onPress={()=>setConfirmDelete(false)}>{copyText('Cancel')}</Button>
      <Button disabled={busy} busy={busy} onPress={deleteThread}>{copyText('Delete conversation')}</Button></Row>
  </Dialog>)} footer={detail&&!approval&&<Row>
    <Button secondary compact disabled={busy} onPress={()=>setConfirmDelete(true)}>{copyText('Delete conversation')}</Button>
  </Row>}>
    {!!(error||approval?.error)&&<Notice error>{error||approval?.error}</Notice>}
    {detail?<>
      {!!earlierError&&<Notice error>{earlierError}</Notice>}
      {start>0&&!!events.length&&<Button compact secondary onPress={earlier}>{copyText('Earlier messages')}</Button>}
      {days.content}
      {approval&&detail.proposal&&detail.requested_at&&<Card>
        <ApprovalActions proposal={{...detail,proposal:detail.proposal,requested_at:detail.requested_at}} busy={approval.busy} onDecide={approval.onDecide}/>
      </Card>}
      </>:!error&&<Notice busy role="status">{copyText('Loading…')}</Notice>}
  </ThreadLayout>;
}
