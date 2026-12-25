import React, {useEffect, useState} from 'react';
import {View} from 'react-native';
import {copyText} from '../platform/i18n';
import {shareInvite} from '../platform/share';
import {tournamentPath, type TournamentLink} from '../core/links';
import {Button, Card, Copy, Notice, Row, Title} from './components';
import {useApp} from './context';

type BracketGame = {code:string; result:string|null; winner?:string|null; ready_by?:string; checked_in?:boolean};
type Timing = {
  ready_seconds:number; turn_seconds:number|null; bank_seconds:number|null;
  increment_seconds:number; delay_seconds:number;
};
type Pair = {players:string[]; winner:string|null; yours:boolean; games:BracketGame[]};
type Day = {start:string; pairs:Pair[]};
type Tournament = {
  id?:string; name:string; status:string; capacity:number; entry_tokens:number;
  entrant_count?:number; rules?:string; registered_account?:boolean; entered?:boolean;
  start?:string; champion?:string|null; rounds?:Day[]; timing?:Timing|null;
};

function endpoint(code:string, edition?:string) {
  return '/tournaments'+tournamentPath(code,edition).slice('/tournament'.length);
}

function startTime(value:string) {
  return new Intl.DateTimeFormat(undefined,{
    month:'short',day:'numeric',hour:'numeric',
    minute:'2-digit',timeZoneName:'short',
  }).format(new Date(value));
}

function duration(seconds:number) {
  return seconds % 60 === 0
    ? copyText('{v0} min',{v0:seconds/60})
    : copyText('{v0} sec',{v0:seconds});
}

export function TournamentMode({code}:{code:string}) {
  const {p,openTournament}=useApp();
  const [availableCode,setAvailableCode]=useState<string>();
  useEffect(()=>{
    if(!p.network)return;
    let active=true;
    void p.actions.request('GET',endpoint(code),undefined,'inline').then((row:Tournament)=>{
      if(active&&typeof row.status==='string')setAvailableCode(code);
    }).catch(()=>{});
    return ()=>{active=false;};
  },[p.actions,p.network,code]);
  if(availableCode!==code||!openTournament)return null;
  return <Card testID="play-tournament" style={{gap:8}}>
    <Title small>{copyText('Tournament')}</Title>
    <Copy muted>{copyText('64 players · 300 tokens to enter · $20 Amazon gift card')}</Copy>
    <Row><Button onPress={()=>openTournament(code)}>{copyText('Tournament')}</Button></Row>
  </Card>;
}

export function TournamentPage({target,watch}:{target:TournamentLink;watch:(code:string)=>void}) {
  const {p,openAccount,run,notifyStatus}=useApp();
  const [row,setRow]=useState<Tournament>();
  const [error,setError]=useState('');
  const [confirm,setConfirm]=useState(false);
  const [joining,setJoining]=useState(false);
  const [checkingIn,setCheckingIn]=useState(false);
  const [ownBracket,setOwnBracket]=useState(false);
  const path=endpoint(target.id,target.edition);
  useEffect(()=>{
    let active=true;
    const read=()=>void p.actions.request('GET',path,undefined,'inline').then((data:Tournament)=>{
      if(active){setRow(data);setError('');}
    }).catch((reason:unknown)=>{
      if(active)setError(reason instanceof Error?reason.message:String(reason));
    });
    read();
    const interval=setInterval(read,10000);
    return ()=>{active=false;clearInterval(interval);};
  },[p.actions,path,p.account?.id,p.network]);
  const enter=async()=>{
    if(!row?.id||joining)return;
    setJoining(true);
    try{
      await p.actions.request('POST',endpoint(target.id)+'/enter',{tournament_id:row.id,accept_rules:true},'inline');
      setRow(await p.actions.request('GET',path,undefined,'inline'));
      void p.actions.refreshProfile().catch(()=>{});
      setConfirm(false);
    }catch(reason){
      setError(reason instanceof Error?reason.message:String(reason));
    }finally{setJoining(false);}
  };
  const ready=async(game:BracketGame)=>{
    if(!row?.id||checkingIn)return;
    setCheckingIn(true);
    try{
      const view=await p.actions.request('POST',endpoint(target.id)+'/ready',{
        tournament_id:row.id,match_code:game.code,
      },'inline');
      setRow(view);
      setError('');
      watch(game.code);
    }catch(reason){
      setError(reason instanceof Error?reason.message:String(reason));
    }finally{
      setCheckingIn(false);
    }
  };
  const timing=row?.timing;
  const turnSeconds=timing?timing.turn_seconds:60;
  const roundNames=['Round of 64','Round of 32','Round of 16','Quarterfinals','Semifinals','Final'];
  const labels:Record<string,string>={closed:'No tournament is open',registration:'Registration open',
    scheduled:'Registration closed',playing:'Tournament in progress',paused:'Tournament paused for review',
    review:'Integrity review in progress',held:'Prize awaiting review',awarded:'Tournament complete',
    cancelling:'Tournament cancelled. Refunds in progress.',cancelled:'Tournament cancelled'};
  const finished:Record<string,string>={win:'Finished',draw:'Draw',timed_out:'Time expired',
    player_left:'Resigned',missing:'Match unavailable',no_show:'Missed check-in'};
  return <View testID="tournament-page" style={{gap:12}}>
    <Card style={{gap:8}}>
      <Title>{row?copyText('{v0} Tournament',{v0:row.name}):copyText('Tournament')}</Title>
      <Copy>{copyText('64 places · 300 tokens · $20 Amazon.com Gift Card for the winner')}</Copy>
      {row&&<Copy accessibilityLiveRegion="polite">{copyText(labels[row.status]??row.status)}
        {row.entrant_count!=null?' · '+copyText('{v0} of {v1} places filled',{v0:row.entrant_count,v1:row.capacity}):''}</Copy>}
      {row?.start&&<Copy>{copyText('First matches: {v0}',{v0:startTime(row.start)})}</Copy>}
      {row?.champion&&<Copy>{copyText('Winner: {v0}',{v0:row.champion})}</Copy>}
      {row?.entered&&<Copy>{copyText('You’re entered.')}</Copy>}
      {row&&<Row><Button compact secondary onPress={()=>void run(async()=>{
        const url=new URL(tournamentPath(target.id,row.id),p.baseUrl).href;
        if(await shareInvite(url)==='copied')notifyStatus(copyText('Tournament link copied.'));
      })}>{copyText('Share tournament')}</Button></Row>}
      {error&&<Notice error>{error}</Notice>}
      {row?.status==='registration'&&!row.entered&&!target.edition&&
        (!row.registered_account?<Row><Button onPress={openAccount}>{copyText('Sign in to enter')}</Button></Row>:
          confirm?<><Copy>{copyText('By entering, you agree to the tournament rules and spend 300 tokens.')}</Copy>
            <Row><Button disabled={joining||!p.network} onPress={()=>void enter()}>{copyText('Confirm entry')}</Button>
              <Button secondary disabled={joining} onPress={()=>setConfirm(false)}>{copyText('Cancel')}</Button></Row></>:
            <Row><Button onPress={()=>setConfirm(true)}>{copyText('Enter for 300 tokens')}</Button></Row>)}
    </Card>
    <Card style={{gap:8}}>
      <Title small>{copyText('Rules')}</Title>
      <Copy>{copyText('Sign in with a linked account to enter. Registration closes when all 64 places are filled.')}</Copy>
      <Copy>{copyText('One knockout round per day for six days. Rounds start at 12:00 p.m. EST (17:00 UTC year-round).')}</Copy>
      {timing?.ready_seconds? <Copy>{copyText('Check in within {v0}. The match starts when both players are ready.',{v0:duration(timing.ready_seconds)})}</Copy>:null}
      {turnSeconds!==null&&<Copy>{copyText('{v0} per turn',{v0:duration(turnSeconds)})}</Copy>}
      {timing?.bank_seconds!=null&&<Copy>{copyText('{v0} in the time bank per player',{v0:duration(timing.bank_seconds)})}</Copy>}
      {timing&&timing.increment_seconds>0&&<Copy>{copyText('{v0} seconds added to your bank after each turn.',{v0:timing.increment_seconds})}</Copy>}
      {timing&&timing.delay_seconds>0&&<Copy>{copyText('Your time bank starts counting down {v0} seconds into each turn.',{v0:timing.delay_seconds})}</Copy>}
      <Copy>{copyText('The first-round bracket is drawn when registration closes. A draw is replayed with swapped seats up to twice. Unresolved pairings pause for review. Running out of time or resigning forfeits the match when the other player can advance.')}</Copy>
      {timing?.ready_seconds? <Copy>{copyText('If one player misses check-in, the other advances. If both miss it, the pairing goes to review.')}</Copy>:null}
      <Copy>{copyText('One entry per person. Play every match to win. Bots, personal agents, outside coaching, alternate accounts, collusion and intentional losses are prohibited.')}</Copy>
      <Copy>{copyText('Anyone can watch. Signed-in spectators can message players subject to their chat settings. Keep messages free of coaching and harassment.')}</Copy>
      <Copy>{copyText('After an integrity review, BuildPlay sends the prize to the winner in a private chat. Suspicious results may delay delivery.')}</Copy>
      {row?.rules&&<Copy>{row.rules}</Copy>}
    </Card>
    {Boolean(row?.rounds?.length)&&<Row><Title small>{copyText('Bracket')}</Title>
      {row?.entered&&<Button compact secondary onPress={()=>setOwnBracket(value=>!value)}>
        {copyText(ownBracket?'Show all pairings':'Show my pairings')}</Button>}</Row>}
    {row?.rounds?.map((day,index)=>{
      const pairs=ownBracket?day.pairs.filter(pair=>pair.yours):day.pairs;
      if(!pairs.length)return null;
      return <Card key={index} style={{gap:10}}>
        <Title small>{copyText(roundNames[index])}</Title>
        <Copy muted>{startTime(day.start)}</Copy>
        {pairs.map(pair=><View key={pair.players.join('|')+day.pairs.indexOf(pair)} style={{gap:4}}>
          <Copy>{pair.players.join(' vs. ')}{pair.yours?' · '+copyText('Your pairing'):''}</Copy>
          {!pair.games.length&&<Copy muted>{copyText('Scheduled')}</Copy>}
          {pair.games.map((game,i)=><Row key={game.code}>
            {game.ready_by?<Copy muted>{copyText('Check in by {v0}',{v0:startTime(game.ready_by)})}</Copy>:
              <Copy muted>{game.winner?copyText('Winner: {v0}',{v0:game.winner}):
                copyText(game.result?(finished[game.result]??game.result):'In progress')}</Copy>}
            {game.ready_by&&pair.yours&&!game.checked_in&&row.status==='playing'&&
              <Button compact disabled={checkingIn||!p.network} onPress={()=>void ready(game)}>{copyText('I’m ready')}</Button>}
            {(!game.ready_by||game.checked_in)&&game.result!=='missing'&&game.result!=='no_show'&&
              <Button compact secondary onPress={()=>watch(game.code)}>
                {copyText(!game.result&&pair.yours?'Open match':i?'Watch replay':'Watch match')}</Button>}
          </Row>)}
        </View>)}
      </Card>;
    })}
  </View>;
}
