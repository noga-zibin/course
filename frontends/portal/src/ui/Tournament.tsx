import React, {useEffect, useRef, useState} from 'react';
import {Platform, ScrollView, useWindowDimensions, View, type ViewStyle} from 'react-native';
import {copyText, getLocale, t} from '../platform/i18n';
import {shareInvite} from '../platform/share';
import {ApiError} from '../core/api';
import {tournamentPath, type TournamentLink, type TournamentTier} from '../core/links';
import {formatActivityTimestamp} from './activity-timestamp';
import {Button, Card, colors, Copy, Dialog, LoadingSpinner, Notice, Row, Title} from './components';
import {useApp} from './context';
import {GameDetailCover} from './GameCover';
import {startTime,TournamentMatchStart,TournamentStart} from './TournamentStart';

type BracketGame = {code:string; result:string|null; winner?:string|null; ready_by?:string; checked_in?:boolean; assigned?:boolean; computer_won?:boolean};
type Timing = {
  ready_seconds:number; turn_seconds:number|null; bank_seconds:number|null;
  increment_seconds:number; delay_seconds:number;
};
type Pair = {players:string[]; winner:string|null; yours:boolean; bye?:boolean; table_number?:number; done?:boolean; advancing?:string[]; computers_advancing?:number; computer_count?:number; games:BracketGame[]};
type Day = {start:string; final?:boolean; pairs:Pair[]};
const roundFinished=(day:Day)=>day.pairs.length>0&&day.pairs.every(pair=>pair.done||pair.bye||pair.winner);
const finishedEdition=(status:string)=>status==='awarded'||status==='cancelled';
type HistoryEntry = {id:string;start:string|null;status:'awarded'|'cancelled';champion:string|null; champion_is_computer?:boolean};
type HistoryPage = {items:HistoryEntry[];next_cursor:string|null};
export type PersonalTournamentResult = {
  name:string; eliminated_round?:number|null; personal_winner_tokens?:number|null; personal_runner_up_tokens?:number|null;
};
type Tournament = PersonalTournamentResult & {
  id?:string; status:string; capacity:number; minimum:number; entry_tokens:number;
  cover_url?:string;
  standard_entry_tokens?:number; facebook_waiver_available?:boolean; facebook_waiver_used?:boolean;
  table_size?:number; medium_bots?:boolean; single_winner?:boolean; champion_is_computer?:boolean; runner_up_is_computer?:boolean;
  tier?:TournamentTier; tier_name?:string|null; can_enter?:boolean; gift_card_usd?:number|null;
  winner_tokens?:number|null; runner_up_tokens?:number|null; runner_up?:string|null;
  entrant_count?:number; rules?:string; rules_revision?:number; registered_account?:boolean; entered?:boolean; withdrawal_entry_id?:string|null; withdrawal_tokens?:number;
  start?:string; champion?:string|null; rounds?:Day[]; timing?:Timing|null;
};

export function tournamentEndpoint(code:string, edition?:string, tier?:TournamentTier) {
  return '/tournaments'+tournamentPath(code,edition,tier).slice('/tournament'.length);
}

export function checkInTournamentMatch(request:ReturnType<typeof useApp>['p']['actions']['request'],
  code:string, edition:string, matchCode:string):Promise<Tournament> {
  return request('POST',tournamentEndpoint(code)+'/ready',{
    tournament_id:edition,match_code:matchCode,
  },'inline');
}

export function tierName(tier?:TournamentTier, name?:string|null) {
  return name || (tier==='regular'?copyText('Regular tournament', {}, 'Tournament'):copyText('Rewarded tournament'));
}

function prizeSummary(row:Tournament) {
  if(row.tier==='regular'&&(row.table_size??2)>2)return copyText('The winner gets the entry pool.');
  if(row.tier==='regular')return copyText('The winner gets the entry pool. Second place gets an extra 10%.', {},
    'First place wins the full entry pool. Second place gets a separate prize equal to 10% of the pool, rounded down.');
  return copyText('The winner gets a ${v0} Amazon gift card.',{v0:row.gift_card_usd??20});
}

const labels:Record<string,string>={closed:'No tournament is open',registration:'Registration open',
    scheduled:'Start scheduled',playing:'Tournament in progress',paused:'Tournament paused for review',
    review:'Integrity review in progress',held:'Prize awaiting review',awarded:'Tournament complete',
    cancelling:'Tournament cancelled. Refunds in progress.',cancelled:'Tournament cancelled'};

export function tournamentStatus(status:string) {
  return copyText(labels[status]??status);
}

function duration(seconds:number) {
  return seconds % 60 === 0
    ? copyText('{v0} min',{v0:seconds/60})
    : copyText('{v0} sec',{v0:seconds});
}

async function readHistoryPage(request:ReturnType<typeof useApp>['p']['actions']['request'],
  code:string,tier:TournamentTier,viewedId?:string,currentId?:string,cursor?:string|null):Promise<HistoryPage> {
  const query=new URLSearchParams({tier});
  while(true){
    if(cursor)query.set('cursor',cursor);
    const page:HistoryPage=await request('GET',`/tournaments/${code}/history?${query}`,undefined,'inline');
    const items=page.items.filter(item=>item.id!==viewedId&&item.id!==currentId);
    // A page can contain only other tiers or the bracket already on screen.
    if(items.length||!page.next_cursor)return {...page,items};
    cursor=page.next_cursor;
  }
}

function TournamentHistory({code,tier,edition,viewedId}:{
  code:string;tier:TournamentTier;edition?:string;viewedId?:string;
}) {
  const {p,openTournament}=useApp();
  const request=p.actions.request;
  const canNavigate=Boolean(openTournament);
  const [current,setCurrent]=useState<Tournament>();
  const [history,setHistory]=useState<HistoryPage|null>(null);
  const [expanded,setExpanded]=useState(false);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState<'initial'|'more'>();
  const [historyAttempt,retryHistory]=useState(0);
  useEffect(()=>{
    if(!canNavigate||!p.network)return;
    let active=true;
    setError(undefined);
    const read=async()=>{
      const candidate:Tournament|undefined=edition?
        await request('GET',tournamentEndpoint(code,undefined,tier),undefined,'inline').catch(reason=>{
          if(!(reason instanceof ApiError&&reason.status===404))throw reason;
          return undefined;
        }):undefined;
      if(!active)return;
      const latest=candidate&&!finishedEdition(candidate.status)?candidate:undefined;
      setCurrent(latest);
      const page=await readHistoryPage(request,code,tier,viewedId,latest?.id);
      if(active)setHistory(page);
    };
    void read().catch(()=>{if(active)setError('initial');});
    return ()=>{active=false;};
  },[code,tier,edition,viewedId,request,canNavigate,p.network,historyAttempt]);
  const load=async()=>{
    if(loading||!history?.next_cursor)return;
    setLoading(true);
    setError(undefined);
    try{
      const page=await readHistoryPage(request,code,tier,viewedId,current?.id,history.next_cursor);
      setHistory({items:[...history.items,...page.items],next_cursor:page.next_cursor});
    }catch{setError('more');}
    finally{setLoading(false);}
  };
  const showCurrent=Boolean(edition&&current&&current.status!=='closed'&&current.id!==viewedId);
  const hasPrevious=Boolean(history?.items.length);
  if(!openTournament||(!showCurrent&&!hasPrevious&&error!=='initial'))return null;
  const open=(id?:string)=>openTournament(code,tier,id);
  return <Card testID="tournament-history" style={{gap:10}}>
    <Row>
      {hasPrevious&&<Title small>{copyText('Previous tournaments')}</Title>}
      {showCurrent&&<Button compact secondary onPress={()=>open()}>{copyText('Current tournament')}</Button>}
    </Row>
    {hasPrevious&&!expanded&&<Row><Button compact secondary onPress={()=>setExpanded(true)}>
      {copyText('Show previous tournaments')}
    </Button></Row>}
    {expanded&&history?.items.map(item=><Row key={item.id} style={{justifyContent:'space-between'}}>
      <View style={{flex:1}}>
        {item.start&&<Copy>{formatActivityTimestamp(item.start,p.locale)}</Copy>}
        {item.champion_is_computer&&<Copy muted small>{copyText('Computer won')}</Copy>}
        {item.champion&&<Copy muted small>{copyText('Winner: {v0}',{v0:item.champion})}</Copy>}
        {item.status==='cancelled'&&<Copy muted small>{copyText('Tournament cancelled')}</Copy>}
      </View>
      <Button compact secondary onPress={()=>open(item.id)}>{copyText('View bracket')}</Button>
    </Row>)}
    {error&&<Notice error>{copyText('Could not load previous tournaments.')}</Notice>}
    {error==='initial'&&<Row>
      <Button compact secondary disabled={!p.network} onPress={()=>retryHistory(attempt=>attempt+1)}>
        {copyText('Try again')}
      </Button>
    </Row>}
    {expanded&&history?.next_cursor&&<Row>
      <Button compact secondary disabled={loading||!p.network} onPress={()=>void load()}>
        {loading?copyText('Loading…'):error==='more'?copyText('Try again'):copyText('Show older tournaments')}
      </Button>
    </Row>}
  </Card>;
}

function bracketTables(day:Day) {
  return new Map(day.pairs.map((pair,index)=>[(pair.table_number??index+1)-1,pair]));
}

function fullBracket(rounds:Day[]):Day[] {
  const days=[...rounds];
  // A single visible table can still be a semifinal. Project the remaining
  // rounds from the opening field, using the same slots as the branch order.
  while(days.length){
    const day=days[days.length-1];
    const width=Math.floor(days[0].pairs.length/(2**(days.length-1)));
    if(width<2)break;
    const previous=bracketTables(day);
    const pairs:Pair[]=[];
    for(let index=0;index+1<width;index+=2){
      const players=[index,index+1].map(slot=>{
        const pair=previous.get(slot);
        if(!pair&&day.final===false)return copyText('Computer (Medium)');
        return pair?.winner||copyText('Winner of pairing {v0}',{v0:slot+1});
      });
      pairs.push({players, winner:null,yours:false,games:[]});
    }
    days.push({start:'',pairs});
  }
  return days;
}

function bracketOrder(days:Day[]) {
  // The API omits tables with no human entrants. Keep their slots so the
  // remaining tables stay aligned with their original feeders.
  const order=days.map((day,round)=>Array.from({
    length:Math.max(day.pairs.length,Math.floor(days[0].pairs.length/(2**round))),
  },(_,index)=>index));
  const firstPair=days[0].pairs.findIndex(pair=>pair.yours);
  if(firstPair<0)return order;

  // Follow the player's branch from the final down, keeping each pair of feeders together.
  for(let round=days.length-2;round>=0;round--){
    const playerPair=Math.floor(firstPair/(2**round));
    const feeders=order[round+1].flatMap(parent=>{
      const first=parent*2;
      const second=first+1;
      return second===playerPair?[second,first]:[first,second];
    });
    order[round]=[...feeders,...order[round].slice(feeders.length)];
  }
  return order;
}

function BracketTree({rounds,counting,archived,children}:{
  rounds:Day[];counting:boolean;archived:boolean;children:(pair:Pair,start:string)=>React.ReactNode;
}) {
  const {p}=useApp();
  const days=fullBracket(rounds);
  const order=bracketOrder(days);
  const maxGames=Math.max(0,...rounds.flatMap(day=>day.pairs.map(pair=>pair.games.length)));
  const height=136+maxGames*76;
  const connectorWidth=24;
  return <ScrollView horizontal testID="tournament-tree" style={{flexGrow:0}} contentContainerStyle={{paddingBottom:12}}>
    {days.map((day,round)=>{
      const pitch=height*(2**round);
      const connects=round<days.length-1;
      const pairs=bracketTables(day);
      return <View key={round} testID={`tournament-round-${round+1}`} style={{width:260+(connects?connectorWidth:0)}}>
        <View style={{minHeight:88,gap:4}}>
          <Title small>{round===days.length-1?copyText('Final'):copyText('Round {v0}',{v0:round+1})}</Title>
          {day.start&&<TournamentStart startsAt={day.start} locale={p.locale} counting={counting}
            historical={archived||roundFinished(day)} muted small/>}
        </View>
        {order[round].map((pairIndex,index)=>{
          const pair=pairs.get(pairIndex);
          if(!pair)return <View key={pairIndex} style={{height:pitch}}/>;
          return <View key={pairIndex} style={{height:pitch,justifyContent:'center',paddingRight:connects?connectorWidth:0}}>
          {connects&&<View pointerEvents="none" style={{position:'absolute',right:0,top:index%2?0:'50%',width:connectorWidth,height:pitch/2}}>
            <View style={{position:'absolute',width:connectorWidth/2,right:connectorWidth/2,top:index%2?'100%':0,borderTopWidth:1,borderColor:colors.border}}/>
            <View style={{position:'absolute',height:'100%',right:connectorWidth/2,borderRightWidth:1,borderColor:colors.border}}/>
            {index%2===0&&<View style={{position:'absolute',width:connectorWidth/2,right:0,top:'100%',borderTopWidth:1,borderColor:colors.border}}/>}
          </View>}
          <Card style={{gap:6,minHeight:100,padding:12,justifyContent:'center'}}>
            <Copy small muted>{copyText('Pairing {v0}',{v0:pairIndex+1})}</Copy>
            {children(pair,day.start)}
          </Card>
        </View>})}
      </View>;
    })}
  </ScrollView>;
}

export function TournamentMode({code,tier,style}:{code:string;tier:TournamentTier;style?:ViewStyle}) {
  const {p,openTournament}=useApp();
  const scope=JSON.stringify([p.baseUrl,p.account?.id,p.accountGeneration,code,tier]);
  const [available,setAvailable]=useState<{scope:string;row:Tournament}>();
  useEffect(()=>{
    if(!p.network)return;
    let active=true;
    const refresh=()=>void p.actions.request('GET',tournamentEndpoint(code,undefined,tier),undefined,'inline').then((row:Tournament)=>{
      if(active&&typeof row.status==='string'&&(tier==='gift_card'||row.tier===tier))setAvailable({scope,row});
    }).catch(()=>{});
    refresh();
    const timer=setInterval(refresh,30000);
    return ()=>{active=false;clearInterval(timer);};
  },[p.actions,p.network,code,tier,scope]);
  if(available?.scope!==scope||!openTournament)return null;
  const row=available.row;
  const title=tierName(tier,row.tier_name);
  return <Card testID={tier==='regular'?'play-regular-tournament':'play-tournament'} style={{gap:8,...style}}>
    <Title small>{title}</Title>
    {row.entered?<Copy>{copyText('You’re entered.')}</Copy>:
      <Copy muted>{copyText('{v0} minimum players · {v1} tokens to enter',{v0:row.minimum??64,v1:row.entry_tokens})}</Copy>}
    <Copy muted>{prizeSummary(row)}</Copy>
    <Row><Button onPress={()=>openTournament(code,tier)}>{title}</Button></Row>
  </Card>;
}

type Withdrawal = {name:string;entry_tokens:number;withdrawal_tokens?:number};

export function withdrawalAmount(row:Withdrawal) {
  return row.withdrawal_tokens??row.entry_tokens;
}

export function TournamentWithdrawalDialog({tournament,online,onStay,onLeave}:{
  tournament?:Withdrawal;online:boolean;onStay:()=>void;onLeave:()=>void;
}) {
  const refund=tournament?withdrawalAmount(tournament):0;
  return <Dialog compact visible={!!tournament} title={copyText('Leave this tournament?')} onClose={onStay}>
    {tournament&&<>
      {refund>0&&<Copy>{copyText('Leaving {v0} will refund {v1} tokens.',{v0:tournament.name,v1:refund})}</Copy>}
      <Row>
        <Button secondary onPress={onStay}>{copyText('Stay in tournament')}</Button>
        <Button danger disabled={!online} onPress={onLeave}>{copyText('Leave tournament')}</Button>
      </Row>
    </>}
  </Dialog>;
}

export function withdrawalMessage(fee:number) {
  return fee>0?copyText('You left the tournament. Your entry fee was refunded.'):copyText('You left the tournament.');
}

export function FirstRoundNotice({finalized,bye,scheduled,start,mediumBots}:{
  finalized?:boolean;bye?:boolean;scheduled:boolean;start?:string|null;mediumBots?:boolean;
}) {
  if(bye&&start&&Date.parse(start)<=Date.now())return <Copy>{copyText('You skipped Round 1 with a bye.')}</Copy>;
  if(bye&&scheduled)return <Copy>{copyText('You skip the first round and play your first match in Round 2.')}</Copy>;
  if(!scheduled)return null;
  return <Copy>{copyText(mediumBots||finalized?'You’re playing in Round 1.':
    'If more players join, it could change whether you play in Round 1. You’ll know for sure when the bracket is finalized one hour before the tournament starts.')}</Copy>;
}

export function TournamentResult({row}:{row:PersonalTournamentResult}) {
  if(row.personal_winner_tokens!=null)return <Copy>{t('notify.tournament_winner_tokens',
    {game:row.name,amount:new Intl.NumberFormat(getLocale()).format(row.personal_winner_tokens)},
    'You won the {game} tournament and received {amount} tokens.')}</Copy>;
  if(row.personal_runner_up_tokens!=null)return <Copy>{t('notify.tournament_runner_tokens',
    {game:row.name,amount:row.personal_runner_up_tokens},
    'You placed second in the {game} tournament and received {amount} tokens.')}</Copy>;
  const round=row.eliminated_round;
  if(!round)return null;
  return <Copy>{copyText('You were eliminated in Round {v0}.',{v0:round})}</Copy>;
}

export function TournamentPage({target,watch,onChange,onEdition}:{target:TournamentLink;watch:(code:string)=>void;
  onChange:()=>void;onEdition?:(edition:{target:TournamentLink;id?:string})=>void}) {
  const {p,openAccount,run,notifyStatus}=useApp();
  const {width}=useWindowDimensions();
  const [row,setRow]=useState<Tournament>();
  useEffect(()=>{onEdition?.({target,id:row?.id});},[target,row?.id,onEdition]);
  const [error,setError]=useState('');
  const [quote,setQuote]=useState<Tournament>();
  const confirm=quote&&row&&quote.id===row.id&&quote.rules_revision===row.rules_revision&&quote.entry_tokens===row.entry_tokens;
  const [joining,setJoining]=useState(false);
  const [leaving,setLeaving]=useState(false);
  const [withdrawalEntry,setWithdrawalEntry]=useState<string>();
  const withdrawal=useRef({pending:false});
  const [checkingIn,setCheckingIn]=useState(false);
  const [ownBracket,setOwnBracket]=useState<boolean>();
  const [promotion,setPromotion]=useState<{scope:string;edition:string}>();
  const tier=row?.tier??target.tier??'gift_card';
  const promotionScope=JSON.stringify([p.baseUrl,p.account?.id,p.accountGeneration,target.id,target.facebookGroup]);
  const promotionEdition=promotion?.scope===promotionScope?promotion.edition:undefined;
  const path=tournamentEndpoint(target.id,promotionEdition??target.edition,target.tier);
  const lastRound=row?.rounds?.at(-1);
  const checkInGame=row?.status==='playing'?lastRound?.pairs.filter(pair=>pair.yours)
    .flatMap(pair=>pair.games).find(game=>game.ready_by&&game.assigned!==false&&!game.checked_in&&!game.result):undefined;
  const nextStart=row?.status==='scheduled'?row.start:
    row?.status==='playing'&&lastRound?.pairs.some(pair=>!pair.bye)&&
      lastRound.pairs.every(pair=>!pair.games.length)?lastRound.start:undefined;
  const firstRoundBye=row?.rounds?.[0]?.pairs.some(pair=>pair.yours&&pair.bye);
  const ownPair=nextStart&&lastRound?.pairs.find(pair=>pair.yours&&!pair.bye&&!pair.games.length);
  const nextMatch=ownPair&&lastRound?{round:row?.rounds?.length??1,start:lastRound.start,players:ownPair.players}:undefined;
  const upcomingRound=nextStart&&row?.status==='playing'&&!row.entered?nextStart:undefined;
  const summaryStart=upcomingRound??(firstRoundBye?undefined:row?.start);
  const archived=Boolean(row&&finishedEdition(row.status));
  const openingRound=row?.rounds?.[0];
  const historicalSummary=archived||(!upcomingRound&&Boolean(openingRound&&roundFinished(openingRound)));
  useEffect(()=>{
    if(!target.facebookGroup||!p.account||!p.network||promotionEdition)return;
    let active=true;
    const visit=()=>void p.actions.request('POST',tournamentEndpoint(target.id)+'/facebook-visit',
      {facebook_group:target.facebookGroup},'inline').then(({edition})=>{
        if(!active)return;
        setPromotion({scope:promotionScope,edition});
        setError('');
        void p.actions.refreshSavedGames().catch(()=>{});
      }).catch(reason=>{
        if(active)setError(reason instanceof Error?reason.message:String(reason));
      });
    visit();
    const interval=setInterval(visit,10000);
    return ()=>{active=false;clearInterval(interval);};
  },[p.actions,p.network,promotionEdition,promotionScope,target.facebookGroup,target.id]);
  useEffect(()=>{
    if(target.facebookGroup&&!promotionEdition)return;
    let active=true;
    const read=()=>{
      const requestVersion=withdrawal.current;
      if(requestVersion.pending)return;
      void p.actions.request('GET',path,undefined,'inline').then((data:Tournament)=>{
        if(active&&withdrawal.current===requestVersion){setRow(data);setError('');}
      }).catch((reason:unknown)=>{
        if(active&&withdrawal.current===requestVersion)setError(reason instanceof Error?reason.message:String(reason));
      });
    };
    read();
    const interval=setInterval(read,10000);
    const delay=nextStart?Date.parse(nextStart)-Date.now():0;
    const startTimer=delay>0&&delay<2**31?setTimeout(read,delay):undefined;
    return ()=>{active=false;clearInterval(interval);clearTimeout(startTimer);};
  },[p.actions,path,p.account?.id,p.network,nextStart,target.facebookGroup,promotionEdition]);
  // Match check-in links carry only the edition. Native must wait for the
  // server to identify a regular bracket before showing its title and rules.
  if(Platform.OS!=='web'&&target.edition&&!target.tier&&!row){
    return <View testID="tournament-page">
      {error?<Notice error>{error}</Notice>:<LoadingSpinner color={colors.accent}/>}
    </View>;
  }
  const enter=async()=>{
    if(!row||joining)return;
    setJoining(true);
    try{
      await p.actions.request('POST',tournamentEndpoint(target.id)+'/enter',{
        tournament_id:row.id??null,tier,entry_tokens:row.entry_tokens,accept_rules:true,rules_revision:row.rules_revision,
      },'inline');
      setRow(await p.actions.request('GET',path,undefined,'inline'));
      void p.actions.refreshProfile().catch(()=>{});
      setQuote(undefined);
      onChange();
    }catch(reason){
      setError(reason instanceof Error?reason.message:String(reason));
    }finally{setJoining(false);}
  };
  const leave=async()=>{
    if(!row?.id||!row.withdrawal_entry_id||withdrawal.current.pending)return;
    withdrawal.current={pending:true};
    setLeaving(true);
    try{
      const updated:Tournament=await p.actions.request('POST',tournamentEndpoint(target.id)+'/leave',{
        tournament_id:row.id,entry_id:row.withdrawal_entry_id,
      },'inline');
      setRow({...updated,cover_url:row.cover_url});
      setError('');
      setQuote(undefined);
      onChange();
      void p.actions.refreshProfile().catch(()=>{});
      notifyStatus(withdrawalMessage(withdrawalAmount(row)));
    }catch(reason){
      setError(reason instanceof Error?reason.message:String(reason));
    }finally{
      withdrawal.current={pending:false};
      setLeaving(false);
    }
  };
  const ready=async(game:BracketGame)=>{
    if(!row?.id||checkingIn)return;
    setCheckingIn(true);
    try{
      const view=await checkInTournamentMatch(p.actions.request,target.id,row.id,game.code);
      setRow({...view,cover_url:row.cover_url});
      setError('');
      onChange();
      notifyStatus(copyText('Ready to play'));
      watch(game.code);
    }catch(reason){
      setError(reason instanceof Error?reason.message:String(reason));
    }finally{
      setCheckingIn(false);
    }
  };
  const showOwnBracket=ownBracket??Boolean(row?.entered);
  const timing=row?.timing;
  const turnSeconds=timing?timing.turn_seconds:60;
  const fourPlayer=row?.table_size===4;
  const groupTable=(row?.table_size??2)>2;
  const singleWinner=row?.single_winner;
  const mediumBots=row?.medium_bots;
  const canEnter=row&&(row.can_enter??row.status==='registration')&&!row.entered;
  const finished:Record<string,string>={win:'Finished',draw:'Draw',timed_out:'Time expired',
    tournament_cancelled:'Tournament cancelled', player_left:'Resigned',missing:'Match unavailable',no_show:'Missed check-in'};
  const showPair=(pair:Pair,start:string)=>{
    const liveGame=pair.yours&&row?.status==='playing'&&pair.games.find(game=>!game.result);
    const games=liveGame&&liveGame!==pair.games[0]
      ? [liveGame,...pair.games.filter(game=>game!==liveGame)]
      : pair.games;
    const computer=copyText('Computer (Medium)');
    const seats=[...pair.players,...Array(pair.computer_count??0).fill(computer)];
    const advanced=[...(pair.advancing??[]),...Array(pair.computers_advancing??0).fill(computer)];
    return <>
      <Copy>{seats.join(' vs. ')}{pair.yours?' · '+copyText('Your pairing'):''}</Copy>
      {!pair.games.length&&<Copy muted>{pair.bye?copyText(start&&Date.parse(start)<=Date.now()?'Advanced with a bye':'Advances with a bye'):
        !mediumBots&&fourPlayer&&pair.players.length<4?copyText('Table awaiting review'):copyText('Scheduled')}</Copy>}
      {games.map(game=>{
        const replay=game.result&&(game.result==='draw'||game!==pair.games[0]);
        return <View key={game.code} style={{gap:4}}>
          <Row>
            {game.ready_by?<Copy muted small>{copyText('Check in by {v0}',{v0:startTime(game.ready_by,p.locale)})}</Copy>:
              <Copy muted small>{game.winner?copyText('Winner: {v0}',{v0:game.winner}):
                copyText(game.computer_won?'Computer won':game.result?(finished[game.result]??game.result):'In progress')}</Copy>}
            {game.winner&&game.result&&game.result!=='win'&&finished[game.result]&&
              <Copy muted small>{copyText(finished[game.result])}</Copy>}
            {(!game.ready_by||game.checked_in)&&game.result!=='missing'&&game.result!=='no_show'&&
              <Button compact secondary onPress={()=>watch(game.code)}>
                {copyText(!game.result&&pair.yours&&game.assigned!==false?'Open match':replay?'Watch replay':'Watch match')}</Button>}
          </Row>
        </View>;
      })}
      {!!advanced.length&&groupTable&&<Copy muted small>{copyText('Advanced · {v0}',{v0:advanced.join(', ')})}</Copy>}
    </>;
  };
  return <>
    {row&&<View testID="page-title"><Title>{row.name}</Title></View>}
    <View testID="tournament-page" style={{gap:12}}>
    <Card testID="tournament-summary" style={{gap:8}}>
      {checkInGame?.ready_by&&<View testID="tournament-check-in" style={{gap:8}}>
        <Copy accessibilityLiveRegion="polite" style={{fontWeight:'700'}}>
          {copyText('Round {v0} check-in is open',{v0:row?.rounds?.length??1})}
        </Copy>
        <Copy>{copyText('Check in by {v0}',{v0:startTime(checkInGame.ready_by,p.locale)})}</Copy>
        <Copy muted small>{mediumBots?copyText('Play starts when everyone checks in or when check-in closes.'):
          fourPlayer?copyText('Play starts after all four players check in.'):
          copyText('Checking in opens the match. Play starts when both players are ready.')}</Copy>
        <Row><Button disabled={checkingIn||!p.network} onPress={()=>void ready(checkInGame)}>{copyText('I’m ready')}</Button></Row>
        {error&&<Notice error>{error}</Notice>}
      </View>}
      {row?.cover_url&&<GameDetailCover uri={new URL(row.cover_url,p.baseUrl).href}
        label={row.name} height={width<600?144:200}/>}
      <Title small>{tierName(tier,row?.tier_name)}</Title>
      {row&&<>
        <Copy>{row.entry_tokens===0
          ?copyText('{v0} minimum players · Free entry',{v0:row.minimum??64})
          :copyText('{v0} minimum players · {v1} tokens to enter',{v0:row.minimum??64,v1:row.entry_tokens})}</Copy>
        {row.facebook_waiver_available&&<Copy>{copyText('Facebook promotion: we waive the {v0}-token tournament entry fee once per verified account.',{v0:row.standard_entry_tokens??300})}</Copy>}
        {target.facebookGroup&&row.facebook_waiver_used&&<Copy>{copyText('You’ve used your one-time waiver. Future tournaments charge the usual entry fee.')}</Copy>}
        <Copy>{prizeSummary(row)}</Copy>
        {row.tier==='regular'&&Boolean(row.entrant_count)&&<Copy>{groupTable
          ? copyText('First place: {v0} tokens',{v0:row.winner_tokens??0})
          : copyText('First place: {v0} tokens · Second place: {v1} tokens',{
            v0:row.winner_tokens??0,v1:row.runner_up_tokens??0,
          })}</Copy>}
      </>}
      {row&&<Copy accessibilityLiveRegion="polite">{tournamentStatus(row.status)}
        {row.entrant_count!=null?' · '+copyText('{v0} entered',{v0:row.entrant_count}):''}</Copy>}
      {row?.entered&&<FirstRoundNotice finalized={Boolean(row.rounds?.length)} bye={firstRoundBye} mediumBots={mediumBots}
        scheduled={row.status==='scheduled'} start={row.start}/>}
      {row&&<TournamentResult row={row}/>}
      {!checkInGame&&(nextMatch?<TournamentMatchStart match={nextMatch} locale={p.locale}/>:summaryStart&&<TournamentStart startsAt={summaryStart} locale={p.locale}
        historical={historicalSummary}
        counting={row?.status==='scheduled'||row?.status==='playing'} label={upcomingRound?'Round starts {v0}':'First matches: {v0}'}/>)}
      {row?.medium_bots&&row.status==='awarded'&&!row.champion&&
        <Copy>{copyText(row.champion_is_computer?'Computer won. First prize was unawarded.':'First prize was unawarded.')}</Copy>}
      {row?.runner_up_is_computer&&tier==='regular'&&<Copy>{copyText('Second prize was unawarded.')}</Copy>}
      {row?.champion&&<Copy>{copyText('Winner: {v0}',{v0:row.champion})}</Copy>}
      {row?.runner_up&&<Copy>{copyText('Second place: {v0}',{v0:row.runner_up})}</Copy>}
      {!checkInGame&&row?.entered&&!row.eliminated_round&&row.personal_winner_tokens==null&&row.personal_runner_up_tokens==null&&
        <Copy>{copyText(archived?'You entered.':'You’re entered.')}</Copy>}
      {row&&<Row>{row.withdrawal_entry_id&&<Button compact secondary disabled={leaving||!p.network}
        onPress={()=>setWithdrawalEntry(row.withdrawal_entry_id??undefined)}>{copyText('Leave tournament')}</Button>}
      <Button compact secondary onPress={()=>void run(async()=>{
        const url=new URL(tournamentPath(target.id,row.id,tier),p.baseUrl).href;
        if(await shareInvite(url)==='copied')notifyStatus(copyText('Tournament link copied.'));
      })}>{copyText('Share tournament')}</Button></Row>}
      {!checkInGame&&error&&<Notice error>{error}</Notice>}
      {canEnter&&
        (!row.registered_account?<Row><Button onPress={openAccount}>{copyText('Sign in to enter')}</Button></Row>:
          row.facebook_waiver_available?<><Copy>{copyText('By registering, you agree to the tournament rules.')}</Copy>
            <Row><Button disabled={joining||!p.network} onPress={()=>void enter()}>{copyText('Register for free')}</Button></Row></>:
          confirm?<><Copy>{copyText('By entering, you agree to the tournament rules and spend {v0} tokens.',{v0:row.entry_tokens})}</Copy>
            <Row><Button disabled={joining||!p.network} onPress={()=>void enter()}>{copyText('Confirm entry')}</Button>
              <Button secondary disabled={joining} onPress={()=>setQuote(undefined)}>{copyText('Cancel')}</Button></Row></>:
            <Row><Button onPress={()=>setQuote(row)}>{copyText('Enter for {v0} tokens',{v0:row.entry_tokens})}</Button></Row>)}
    </Card>
    <TournamentWithdrawalDialog tournament={withdrawalEntry&&row?.withdrawal_entry_id===withdrawalEntry?row:undefined}
      online={p.network} onStay={()=>setWithdrawalEntry(undefined)}
      onLeave={()=>{setWithdrawalEntry(undefined);void leave();}}/>
    {!!row?.rounds?.length&&<Row><Title small>{copyText('Bracket')}</Title>
      {row.entered&&<Button compact secondary onPress={()=>setOwnBracket(!showOwnBracket)}>
        {copyText(showOwnBracket?'Show full bracket':'Show my pairings')}</Button>}</Row>}
    {row?.rounds?.length?showOwnBracket||groupTable||singleWinner?[...row.rounds].reverse().map((day,position)=>{
      const index=row.rounds!.length-1-position;
      const pairs=day.pairs.map((pair,table)=>({pair,table})).filter(({pair})=>!showOwnBracket||pair.yours);
      if(!pairs.length)return null;
      return <Card key={index} style={{gap:10}}>
        <Title small>{(day.final??day.pairs.length===1)?copyText('Final'):copyText('Round {v0}',{v0:index+1})}</Title>
        {pairs.some(({pair})=>!pair.bye)&&<TournamentStart startsAt={day.start} locale={p.locale}
          historical={archived||roundFinished(day)}
          counting={nextMatch?.round!==index+1&&(row.status==='scheduled'||row.status==='playing')} muted/>}
        {pairs.map(({pair,table})=><View key={table} style={{gap:4}}>
          {(groupTable||singleWinner)&&day.pairs.length>1&&<Copy muted small>{copyText('Table {v0}',{v0:pair.table_number??table+1})}</Copy>}
          {showPair(pair,day.start)}
        </View>)}
      </Card>;
    }):<BracketTree rounds={row.rounds} archived={archived} counting={row.status==='scheduled'||row.status==='playing'}>{showPair}</BracketTree>:null}
    <Card style={{gap:8}}>
      <Title small>{copyText('Rules')}</Title>
      <Copy>{copyText('Sign in with a linked account to enter. Once the minimum is reached, the tournament is scheduled for the next noon EST at least one hour away. Entries stay open until one hour before the tournament starts, while places remain.')}</Copy>
      <Copy>{copyText('You can withdraw for a refund until the tournament reaches its minimum. Once it is scheduled, your entry is locked.')}</Copy>
      <Copy>{singleWinner
        ?copyText('Each table seats {v0} players. Only the human winner advances. If a computer wins, nobody advances from that table.',{v0:row?.table_size??2})
        :mediumBots?(fourPlayer
        ?copyText('Up to two players advance from each four-player table. The final crowns one winner.')
        :copyText('Win your match to advance. A medium computer fills an empty seat.'))
        :fourPlayer?copyText('One elimination round per day at noon EST (17:00 UTC). One player advances from each four-player table.'):
        copyText('One knockout round per day at noon EST (17:00 UTC). The number of rounds depends on the final field. Some players may advance with a first-round bye.')}</Copy>
      {timing?.ready_seconds? <Copy>{mediumBots
        ?copyText('Check in within {v0}. Medium computers fill seats when check-in closes.',{v0:duration(timing.ready_seconds)})
        :fourPlayer?copyText('All four players must check in within {v0}.',{v0:duration(timing.ready_seconds)}):
        copyText('Check in within {v0}. The match starts when both players are ready.',{v0:duration(timing.ready_seconds)})}</Copy>:null}
      {turnSeconds!==null&&<Copy>{copyText('{v0} per turn',{v0:duration(turnSeconds)})}</Copy>}
      {timing?.bank_seconds!=null&&<Copy>{copyText('{v0} in the time bank per player',{v0:duration(timing.bank_seconds)})}</Copy>}
      {timing&&timing.increment_seconds>0&&<Copy>{copyText('{v0} seconds added to your bank after each turn.',{v0:timing.increment_seconds})}</Copy>}
      {timing&&timing.delay_seconds>0&&<Copy>{copyText('Your time bank starts counting down {v0} seconds into each turn.',{v0:timing.delay_seconds})}</Copy>}
      <Copy>{singleWinner
        ?copyText('Medium computers fill empty seats and take over for players who resign or run out of time. The match plays to completion. Tied matches can be replayed.')
        :mediumBots?(fourPlayer
        ?copyText('If a player resigns or runs out of time, a medium computer takes over and the match continues. A lone human must beat the computers to advance. A playoff can decide an open qualifying spot.')
        :copyText('If a player resigns or runs out of time, a medium computer takes over and the match continues. Tied matches can be replayed.'))
        :fourPlayer?copyText('Tables are drawn when registration closes. A draw can be replayed twice with rotated seats. A sole remaining player advances after a forfeit or missed check-in. Tables with several remaining players and no winner go to review.'):
        copyText('The first-round bracket is drawn when registration closes. A draw is replayed with swapped seats up to twice. Unresolved pairings pause for review. Running out of time or resigning forfeits the match when the other player can advance.')}</Copy>
      {!!timing?.ready_seconds&&!mediumBots&&!fourPlayer&&<Copy>{copyText('If one player misses check-in, the other advances. If both miss it, the pairing goes to review.')}</Copy>}
      {mediumBots&&<Copy>{copyText(singleWinner?'Prizes go only to humans who earn those places.':
        'Computers can advance and finish in prize places. Prizes go only to humans who earn those places.')}</Copy>}
      <Copy>{copyText('One entry per person. Play every match to win. Bots, personal agents, outside coaching, alternate accounts, collusion and intentional losses are prohibited.')}</Copy>
      <Copy>{copyText('Anyone can watch. Signed-in spectators can message players subject to their chat settings. Keep messages free of coaching and harassment.')}</Copy>
      <Copy>{mediumBots?(tier==='regular'?copyText('BuildPlay automatically credits token prizes.'):
        copyText('BuildPlay sends the winner their prize in a private chat.')):tier==='regular'
        ?copyText('BuildPlay credits token prizes after the integrity review.')
        :copyText('After an integrity review, BuildPlay sends the prize to the winner in a private chat. Suspicious results may delay delivery.')}</Copy>
      {row?.rules&&<Copy>{row.rules}</Copy>}
    </Card>
    {row&&<TournamentHistory key={`${tier}:${row.id??''}`} code={target.id} tier={tier}
      edition={target.edition} viewedId={row.id}/>}
    </View>
  </>;
}
