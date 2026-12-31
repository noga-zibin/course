import React, {useCallback, useEffect, useRef, useState} from 'react';
import {AppState, FlatList, Platform, View} from 'react-native';
import {carouselCard,carouselProps,useCarouselViewport} from './match-carousel';
import {live} from '../core/live';
import type {TournamentTier} from '../core/links';
import {copyText} from '../platform/i18n';
import {formatActivityTimestamp} from './activity-timestamp';
import {Button, Card, colors, Copy, Field, Notice, Row, Title} from './components';
import {text, useApp, type Portal} from './context';
import {checkInTournamentMatch, FirstRoundNotice, tierName, tournamentEndpoint, tournamentStatus, TournamentResult, TournamentWithdrawalDialog, withdrawalAmount, withdrawalMessage, type PersonalTournamentResult} from './Tournament';
import {startTime,TournamentMatchStart,TournamentStart,type UpcomingTournamentMatch} from './TournamentStart';
import {foreground} from './useLiveUpdates';

type TournamentMatch = {
  id:string; code:string; round:number; start:string; players:string[];
  status:'waiting_for_players'|'ongoing'|'over'|'unavailable';
  result:string|null; winner?:string|null; ready_by?:string|null; checked_in?:boolean;
};
type PersonalTournament = PersonalTournamentResult & {
  id:string; code:string; status:string; tier:TournamentTier; tier_name?:string;
  entrant_count:number; minimum:number; entry_tokens:number; winner_tokens?:number;
  runner_up_tokens?:number|null; table_size?:number; gift_card_usd?:number; start:string|null; next_start:string|null;
  champion?:string; runner_up?:string; medium_bots?:boolean; champion_is_computer?:boolean; runner_up_is_computer?:boolean; withdrawal_entry_id?:string|null; withdrawal_tokens?:number;
  first_round_bye?:boolean; first_round_finalized?:boolean; current_match:TournamentMatch|null; matches:TournamentMatch[];
  next_match?:UpcomingTournamentMatch|null;
};
type TournamentPage = {active:PersonalTournament[]; items:PersonalTournament[]; next_cursor:string|null};
const endpoint='/v2/users/me/tournaments';
const emptyPage:TournamentPage={active:[],items:[],next_cursor:null};
const startsSoonMs=120_000;

export function usePersonalTournaments(p:Portal, history:boolean, localOnly:boolean) {
  const [snapshot,setSnapshot]=useState<{scope:string; page:TournamentPage; history:boolean}>();
  const [older,setOlder]=useState<{scope:string; items:PersonalTournament[]; next:string|null}>();
  const [error,setError]=useState<{scope:string; message:string}>();
  const [revision,setRevision]=useState(0);
  const [loadingMore,setLoadingMore]=useState(false);
  const [historyError,setHistoryError]=useState('');
  const moreRequest=useRef<object|null>(null);
  const refreshVersion=useRef(0);
  const [checkIn,setCheckIn]=useState<{scope:string; matchId:string; error?:string}>();
  const checkInRequest=useRef<typeof checkIn>(undefined);
  const scope=JSON.stringify([p.baseUrl,p.account?.id,p.accountGeneration]);
  const refresh=useCallback(()=>setRevision(++refreshVersion.current),[]);
  useEffect(()=>{
    if(!p.ready||!p.account||!p.personalTournaments||localOnly||!p.network)return;
    let active=true;
    const poll=()=>live.poll(['tournaments','matches'],async()=>{
      if(!foreground())return;
      try{
        const page:TournamentPage=await p.actions.request('GET',endpoint+(history?'?history=true':''),undefined,'inline');
        if(active&&refreshVersion.current===revision){setSnapshot({scope,page,history});setError(undefined);}
      }catch(reason){
        if(active&&refreshVersion.current===revision)setError({scope,message:reason instanceof Error?reason.message:String(reason)});
      }
    },10000,0,250);
    let stop=poll();
    const resume=()=>{if(foreground()){stop();stop=poll();}};
    const subscription=AppState.addEventListener('change',resume);
    if(Platform.OS==='web')document.addEventListener('visibilitychange',resume);
    return ()=>{
      active=false;
      stop();
      subscription.remove();
      if(Platform.OS==='web')document.removeEventListener('visibilitychange',resume);
    };
  },[p.ready,p.account?.id,p.personalTournaments,p.network,p.actions,scope,history,localOnly,revision]);
  useEffect(()=>{
    setOlder(undefined);
    setHistoryError('');
    setLoadingMore(false);
    moreRequest.current=null;
  },[scope,history]);
  const page=snapshot?.scope===scope?snapshot.page:emptyPage;
  const shownPast=history&&snapshot?.history?page.items:[];
  const lastPage=older?.scope===scope?older:undefined;
  const next=lastPage?lastPage.next:history&&snapshot?.history?page.next_cursor:null;
  const checkInMatch=async(row:PersonalTournament)=>{
    const match=row.current_match;
    if(!p.network||checkInRequest.current?.scope===scope||
      match?.status!=='waiting_for_players'||match.checked_in)return;
    const request={scope,matchId:match.id};
    checkInRequest.current=request;
    setCheckIn(request);
    let error:string|undefined;
    try{
      await checkInTournamentMatch(p.actions.request,row.code,row.id,match.code);
      if(checkInRequest.current===request){
        p.actions.notifyStatus(copyText('Ready to play'));
        setSnapshot(current=>current?.scope===scope?{
          ...current,page:{...current.page,active:current.page.active.map(tournament=>
            tournament.current_match?.id===match.id?{
              ...tournament,current_match:{...tournament.current_match,checked_in:true},
            }:tournament)},
        }:current);
      }
    }catch(reason){
      error=reason instanceof Error?reason.message:String(reason);
    }finally{
      if(checkInRequest.current===request){
        checkInRequest.current=undefined;
        setCheckIn(error?{...request,error}:undefined);
        refresh();
      }
    }
  };
  const loadMore=async()=>{
    if(!next||moreRequest.current||!p.network)return;
    const request={};
    moreRequest.current=request;
    setLoadingMore(true);
    setHistoryError('');
    try{
      const data:TournamentPage=await p.actions.request('GET',endpoint+'?history=true&cursor='+encodeURIComponent(next),undefined,'inline');
      if(moreRequest.current===request){
        setOlder({scope,items:[...(lastPage?.items??[]),...data.items],next:data.next_cursor});
      }
    }catch(reason){
      if(moreRequest.current===request)setHistoryError(reason instanceof Error?reason.message:String(reason));
    }finally{
      if(moreRequest.current===request){moreRequest.current=null;setLoadingMore(false);}
    }
  };
  const past=[...new Map([...(lastPage?.items??[]),...shownPast].map(row=>[row.id,row])).values()];
  past.sort((a,b)=>(b.start??'').localeCompare(a.start??'')||b.id.localeCompare(a.id));
  return {available:snapshot?.scope===scope,active:page.active,past,next,loadMore,loadingMore,historyError,refresh,
    error:error?.scope===scope?error.message:'',checkInMatch,checkIn:checkIn?.scope===scope?checkIn:undefined};
}

export type PersonalTournaments = ReturnType<typeof usePersonalTournaments>;

const matchResults:Record<string,string>={
  win:'Finished', finished:'Finished', draw:'Draw', timed_out:'Time expired',
  tournament_cancelled:'Tournament cancelled', player_left:'Resigned', missing:'Match unavailable', no_show:'Missed check-in',
};

function timestamp(iso?:string|null) {return iso?Date.parse(iso):Infinity;}
export function TournamentReminder({data,matchId,tournamentId,openTournament,openMatch,openMatches,onHeight}:{
  data:PersonalTournaments; matchId?:string; tournamentId?:string;
  openTournament:(code:string,tier:TournamentTier,id:string)=>void;
  openMatch:(code:string)=>void; openMatches:()=>void; onHeight:(height:number)=>void;
}) {
  const {p}=useApp();
  const rows=data.active;
  const [now,setNow]=useState(Date.now);
  const needsClock=rows.some(row=>row.next_start||row.current_match);
  useEffect(()=>{
    if(!needsClock)return;
    setNow(Date.now());
    const timer=setInterval(()=>{if(foreground())setNow(Date.now());},1000);
    return ()=>clearInterval(timer);
  },[needsClock]);
  const reminders=rows.filter(row=>{
    const match=row.current_match;
    if(match&&match.id===matchId)return false;
    // Check-in and countdowns are already on the bracket. A checked-in or
    // live match still has its own destination.
    const opensMatch=match?.status==='ongoing'||match?.checked_in;
    if(row.id===tournamentId&&!opensMatch)return false;
    if(match?.status==='ongoing')return true;
    if(match)return now<timestamp(match.ready_by);
    return timestamp(row.next_start)-now<=startsSoonMs;
  }).sort((a,b)=>Number(!a.current_match)-Number(!b.current_match)||
    timestamp(a.current_match?.ready_by??a.next_start)-timestamp(b.current_match?.ready_by??b.next_start));
  const row=reminders[0];
  const visible=Boolean(row);
  useEffect(()=>{if(!visible)onHeight(0);},[visible,onHeight]);
  if(!row)return null;
  const match=row.current_match;
  const canCheckIn=match?.status==='waiting_for_players'&&!match.checked_in;
  const checkIn=data.checkIn?.matchId===match?.id?data.checkIn:undefined;
  const startsIn=timestamp(row.next_start)-now;
  const label=match?.status==='ongoing'?'Your tournament match is live':
    match?.checked_in?'Waiting for your opponent':match?'Check in for your tournament match':
      row.status==='playing'?(startsIn>0?'Your next tournament round starts soon':'Your next tournament round is starting'):
      startsIn>0?'Your tournament starts soon':'Your tournament is starting';
  return <View testID="tournament-reminder" onLayout={event=>onHeight(event.nativeEvent.layout.height)} style={{backgroundColor:colors.raised,borderBottomWidth:2,
    borderColor:colors.accent,paddingHorizontal:16,paddingVertical:8}}>
    <Row style={{width:'100%',maxWidth:1200,alignSelf:'center'}}>
      <View style={{flex:1,minWidth:160}}>
        <Copy accessibilityLiveRegion="polite" style={{fontWeight:'800'}}>{copyText(label)}</Copy>
        <Copy small>{row.name} · {tierName(row.tier,row.tier_name)}</Copy>
        {canCheckIn&&match.ready_by&&
          <Copy small>{copyText('Check in by {v0}',{v0:startTime(match.ready_by,p.locale)})}</Copy>}
        {!match&&(row.next_match?<TournamentMatchStart match={row.next_match} locale={p.locale} small/>:
          row.next_start&&<TournamentStart startsAt={row.next_start} locale={p.locale} small/>)}
      </View>
      <Button compact disabled={canCheckIn&&(!p.network||Boolean(data.checkIn&&!data.checkIn.error))}
        busy={Boolean(canCheckIn&&checkIn&&!checkIn.error)} onPress={()=>{
          if(canCheckIn)return data.checkInMatch(row);
          if(match?.status==='ongoing'||match?.checked_in)return openMatch(match.code);
          openTournament(row.code,row.tier,row.id);
        }}>
        {copyText(canCheckIn?'I’m ready':match?'Open match':'Go to tournament')}
      </Button>
      {reminders.length>1&&<Button compact secondary onPress={openMatches}>{copyText('Matches')}</Button>}
    </Row>
    {canCheckIn&&checkIn?.error&&<Notice error>{checkIn.error}</Notice>}
  </View>;
}

function TournamentMatchRow({match,onOpen}:{match:TournamentMatch;onOpen?:(code:string)=>void}) {
  const {p}=useApp();
  const status=match.winner?copyText('Winner: {v0}',{v0:match.winner}):
    copyText(match.result?(matchResults[match.result]??match.result):match.status==='over'?'Finished':match.status==='ongoing'?'In progress':
      match.status==='waiting_for_players'?'Waiting for players':'Match unavailable');
  return <Row>
    <View style={{flex:1,minWidth:160}}>
      <Copy>{match.players.join(' vs. ')}</Copy>
      <Copy small muted>{copyText('Round {v0}',{v0:match.round})} · {formatActivityTimestamp(match.start,p.locale)} · {status}</Copy>
    </View>
    {onOpen&&match.status!=='unavailable'&&match.result!=='missing'&&match.result!=='no_show'&&
      <Button compact secondary onPress={()=>onOpen(match.code)}>{copyText('Watch match')}</Button>}
  </Row>;
}

function TournamentCard({row,past,onOpenMatch,onLeave,leaving,data}:{row:PersonalTournament;past?:boolean;
  data?:PersonalTournaments;
  onOpenMatch:(code:string)=>void;onLeave?:()=>void;leaving?:boolean}) {
  const {p,openTournament}=useApp();
  const open=()=>openTournament?.(row.code,row.tier,row.id);
  const current=row.current_match;
  const refund=withdrawalAmount(row);
  const canCheckIn=current?.status==='waiting_for_players'&&!current.checked_in;
  const checkIn=data?.checkIn?.matchId===current?.id?data?.checkIn:undefined;
  const matches=past?row.matches:[];
  const roundStart=row.status==='playing'?row.next_start:null;
  const start=roundStart??(row.first_round_bye?null:row.start);
  return <Card testID={`my-tournament-${row.id}`} style={{...carouselCard,gap:8}}>
    <Title small>{row.name} · {tierName(row.tier,row.tier_name)}</Title>
    <Copy>{tournamentStatus(row.status)} · {copyText('{v0} entered',{v0:row.entrant_count})}</Copy>
    <FirstRoundNotice finalized={row.first_round_finalized} bye={row.first_round_bye} mediumBots={row.medium_bots}
      scheduled={row.status==='scheduled'} start={row.start}/>
    <TournamentResult row={row}/>
    {past&&row.start?<Copy>{copyText('First matches: {v0}',{v0:formatActivityTimestamp(row.start,p.locale)})}</Copy>
      :row.next_match?<TournamentMatchStart match={row.next_match} locale={p.locale}/>
      :start?<TournamentStart startsAt={start} locale={p.locale} counting={row.status==='scheduled'||row.status==='playing'} label={roundStart?(current?.status==='ongoing'?'Round started {v0}':'Round starts {v0}'):'First matches: {v0}'}/>
      :row.status==='registration'&&<Copy>{copyText('Starts after at least {v0} players enter',{v0:row.minimum})}</Copy>}
    {row.tier==='regular'
      ?<Copy small muted>{(row.table_size??2)>2?copyText('First place: {v0} tokens',{v0:row.winner_tokens??0}):
        copyText('First place: {v0} tokens · Second place: {v1} tokens',
          {v0:row.winner_tokens??0,v1:row.runner_up_tokens??0})}</Copy>
      :<Copy small muted>{copyText('The winner gets a ${v0} Amazon gift card.',{v0:row.gift_card_usd??20})}</Copy>}
    {row.medium_bots&&row.status==='awarded'&&!row.champion&&
      <Copy>{copyText(row.champion_is_computer?'Computer won. First prize was unawarded.':'First prize was unawarded.')}</Copy>}
    {row.runner_up_is_computer&&row.tier==='regular'&&<Copy>{copyText('Second prize was unawarded.')}</Copy>}
    {row.champion&&<Copy>{copyText('Winner: {v0}',{v0:row.champion})}</Copy>}
    {row.runner_up&&<Copy>{copyText('Second place: {v0}',{v0:row.runner_up})}</Copy>}
    {current&&<Copy>{current.players.join(' vs. ')} · {current.status==='ongoing'?copyText('In progress'):current.checked_in?
      ((row.table_size??2)>2?copyText('Waiting for the other players'):copyText('Waiting for your opponent')):
      current.ready_by?copyText('Check in by {v0}',{v0:startTime(current.ready_by)}):copyText('Waiting for players')}</Copy>}
    {canCheckIn&&checkIn?.error&&<Notice error>{checkIn.error}</Notice>}
    <Row>
      {current&&(!canCheckIn||data)&&<Button compact
        disabled={canCheckIn&&(!p.network||Boolean(data?.checkIn&&!data.checkIn.error))}
        busy={Boolean(canCheckIn&&checkIn&&!checkIn.error)}
        onPress={()=>canCheckIn?data?.checkInMatch(row):onOpenMatch(current.code)}>
        {copyText(canCheckIn?'I’m ready':'Open match')}</Button>}
      <Button compact secondary={!!current||past} onPress={open}>{copyText(row.eliminated_round?'View bracket':'Tournament details')}</Button>
      {onLeave&&<Button compact secondary disabled={!p.network||leaving} onPress={onLeave}>
        {refund>0?copyText('Leave tournament and refund {v0} tokens',{v0:refund}):copyText('Leave tournament')}
      </Button>}
    </Row>
    {[...matches].reverse().map(match=><TournamentMatchRow key={match.id} match={match} onOpen={onOpenMatch}/>)}
  </Card>;
}

function tournamentPriority(row:PersonalTournament,now:number) {
  if(row.current_match)return row.current_match.status==='waiting_for_players'&&!row.current_match.checked_in?0:1;
  if(timestamp(row.next_start)-now<=startsSoonMs)return 2;
  return row.status==='playing'?3:4;
}

export function ActiveTournaments({data,onOpenMatch}:{data:PersonalTournaments;onOpenMatch:(code:string)=>void}) {
  const {p,notifyStatus}=useApp();
  const [error,setError]=useState('');
  const pending=useRef<string|null>(null);
  const [leaving,setLeaving]=useState<string|null>(null);
  const [withdrawal,setWithdrawal]=useState<{id:string;entry:string}>();
  const [left,setLeft]=useState<{id:string;entry:string}>();
  const [query,setQuery]=useState('');
  const leave=async(row:PersonalTournament)=>{
    if(pending.current||!row.withdrawal_entry_id)return;
    pending.current=row.id;
    setLeaving(row.id);
    setError('');
    try{
      await p.actions.request('POST',tournamentEndpoint(row.code)+'/leave',{
        tournament_id:row.id,entry_id:row.withdrawal_entry_id,
      },'inline');
      setLeft({id:row.id,entry:row.withdrawal_entry_id});
      notifyStatus(withdrawalMessage(withdrawalAmount(row)));
      void p.actions.refreshProfile().catch(()=>{});
    }catch(reason){
      setError(reason instanceof Error?reason.message:String(reason));
    }finally{
      pending.current=null;
      setLeaving(null);
      data.refresh();
    }
  };
  const now=Date.now();
  const rows=data.active.filter(row=>!left||row.id!==left.id||row.withdrawal_entry_id!==left.entry).sort((a,b)=>
    tournamentPriority(a,now)-tournamentPriority(b,now)||b.entrant_count-a.entrant_count||
    timestamp(a.next_start)-timestamp(b.next_start)||a.name.localeCompare(b.name));
  const searchable=rows.length>carouselProps.initialNumToRender;
  const term=searchable?query.trim().toLowerCase():'';
  const shown=term?rows.filter(row=>row.name.toLowerCase().includes(term)||row.code.toLowerCase().includes(term)):rows;
  const confirmed=withdrawal&&rows.find(row=>row.id===withdrawal.id&&row.withdrawal_entry_id===withdrawal.entry);
  if(!rows.length&&!error&&!data.error)return null;
  return <View testID="active-tournaments" style={{gap:12}}>
    {!!rows.length&&<Title small>{copyText('Your tournaments')} · {rows.length}</Title>}
    {(error||data.error)&&<Notice error>{error||data.error}</Notice>}
    {searchable&&<Field label={text(p,'ui.games.search','Search games')} value={query}
      autoCorrect={false} onChangeText={setQuery}/>}
    {!shown.length&&!!term&&<Copy muted>{copyText('No items found.')}</Copy>}
    {!!shown.length&&<FlatList {...carouselProps} key={term} testID="active-tournaments-carousel"
      data={shown} keyExtractor={row=>row.id} renderItem={({item:row})=>{
        const entry=row.withdrawal_entry_id;
        return <TournamentCard row={row} data={data} onOpenMatch={onOpenMatch}
          leaving={leaving!==null} onLeave={entry?()=>setWithdrawal({id:row.id,entry}):undefined}/>;
      }}/>}
    <TournamentWithdrawalDialog tournament={confirmed} online={p.network} onStay={()=>setWithdrawal(undefined)}
      onLeave={()=>{setWithdrawal(undefined);if(confirmed)void leave(confirmed);}}/>
  </View>;
}

type HistoryItem={row:PersonalTournament;match?:TournamentMatch};
type HistoryProps={data:PersonalTournaments;onOpenMatch:(code:string)=>void};

export function PastTournaments({data,onOpenMatch}:HistoryProps) {
  const finished=data.active.flatMap(row=>row.matches.filter(match=>match.status==='over')
    .map(match=>({row,match}))).sort((a,b)=>b.match.start.localeCompare(a.match.start)||b.match.round-a.match.round);
  if(!finished.length&&!data.past.length&&!data.next)return null;
  return <TournamentHistory data={data} onOpenMatch={onOpenMatch}
    items={[...finished,...data.past.map(row=>({row}))]}/>;
}

function TournamentHistory({data,onOpenMatch,items}:HistoryProps&{items:HistoryItem[]}) {
  const {p}=useApp();
  const {anchor,approachingEnd,scrollProps}=useCarouselViewport(items.length);
  useEffect(()=>{
    if(approachingEnd&&p.network&&data.next)void data.loadMore();
  },[approachingEnd,p.network,data.next]);
  return <View testID="past-tournaments" style={{gap:12}}>
    <Title small>{copyText('Past tournaments and tournament matches')}</Title>
    <View {...anchor}>
      <FlatList {...carouselProps} {...scrollProps} testID="past-tournaments-carousel"
        data={items} keyExtractor={({row,match})=>match?'match-'+match.id:'tournament-'+row.id}
        renderItem={({item:{row,match}})=>match?<Card style={{...carouselCard,gap:8}}>
          <Title small>{row.name} · {tierName(row.tier,row.tier_name)}</Title>
          <TournamentMatchRow match={match} onOpen={onOpenMatch}/>
        </Card>:<TournamentCard row={row} past onOpenMatch={onOpenMatch}/>}/>
    </View>
    {!!data.historyError&&<Notice error>{data.historyError}</Notice>}
    {!!data.historyError&&data.next&&<Button secondary disabled={!p.network} onPress={data.loadMore}>{copyText('Retry')}</Button>}
    {data.loadingMore&&<Copy muted accessibilityLiveRegion="polite">{copyText('Loading…')}</Copy>}
  </View>;
}
