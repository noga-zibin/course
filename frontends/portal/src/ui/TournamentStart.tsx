import React, {useEffect,useMemo,useState} from 'react';
import {copyText} from '../platform/i18n';
import {formatActivityTimestamp} from './activity-timestamp';
import {Copy} from './components';

const second=1000;

export function startTime(value:string,locale?:string) {
  return new Intl.DateTimeFormat(locale,{
    year:'numeric',month:'short',day:'numeric',hour:'numeric',
    minute:'2-digit',timeZoneName:'short',
  }).format(new Date(value));
}

export function useTournamentCountdown(startsAt:string|null|undefined, locale:string) {
  const deadline=startsAt?Date.parse(startsAt):NaN;
  const [clock,setClock]=useState(()=>({deadline,now:Date.now()}));
  const now=clock.deadline===deadline?clock.now:Date.now();
  const remaining=deadline-now;
  const number=useMemo(()=>new Intl.NumberFormat(locale,{
    minimumIntegerDigits:2,useGrouping:false,
  }),[locale]);
  useEffect(()=>{
    if(!Number.isFinite(deadline))return;
    let timer:ReturnType<typeof setTimeout>|undefined;
    const tick=()=>{
      const current=Date.now();
      setClock({deadline,now:current});
      const left=deadline-current;
      if(left>0)timer=setTimeout(tick,left%second||second);
    };
    tick();
    return ()=>clearTimeout(timer);
  },[deadline]);
  if(!Number.isFinite(remaining)||remaining<=0)return '';

  const seconds=Math.ceil(remaining/second);
  const duration=[Math.floor(seconds/3600),Math.floor(seconds/60)%60,seconds%60]
    .map(value=>number.format(value)).join(':');
  return copyText('Starts in {v0}',{v0:duration});
}

export function TournamentStart({startsAt,locale,label,small,muted,counting=true,historical=false}:{
  startsAt:string;locale:string;label?:string;small?:boolean;muted?:boolean;counting?:boolean;historical?:boolean;
}) {
  const countdown=useTournamentCountdown(counting&&!historical?startsAt:undefined,locale);
  const date=historical?formatActivityTimestamp(startsAt,locale):startTime(startsAt,locale);
  return <>
    <Copy small={small} muted={muted}>{label?copyText(label,{v0:date}):date}</Copy>
    {countdown&&<Copy small={small} testID="tournament-countdown"
      style={{fontWeight:'700',fontVariant:['tabular-nums']}}>{countdown}</Copy>}
  </>;
}

export type UpcomingTournamentMatch = {round:number;start:string;players:string[]};

export function TournamentMatchStart({match,locale,small}:{
  match:UpcomingTournamentMatch;locale:string;small?:boolean;
}) {
  return <>
    <Copy small={small} style={{fontWeight:'700'}}>{copyText('Your next match · Round {v0}',{v0:match.round})}</Copy>
    <Copy small={small}>{match.players.join(' vs. ')}</Copy>
    <TournamentStart startsAt={match.start} locale={locale} small={small}/>
  </>;
}
