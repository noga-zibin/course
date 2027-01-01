import React,{useEffect,useState} from 'react';
import {Text} from 'react-native';
import {copyText} from '../platform/i18n';

function clockText(milliseconds:number) {
  const seconds=Math.max(0,Math.ceil(milliseconds/1000));
  const hours=Math.floor(seconds/3600);
  const minutes=Math.floor(seconds/60)%60;
  const prefix=hours ? `${hours}:${String(minutes).padStart(2,'0')}` : String(minutes);
  return `${prefix}:${String(seconds%60).padStart(2,'0')}`;
}

export function TurnClock({deadline,serverTime,compact=false,bankMs}: {
  deadline?:string|null;serverTime?:string|null;compact?:boolean;bankMs?:number;
}) {
  const [clock,setClock]=useState('');
  const expires=Date.parse(deadline || '');
  useEffect(()=>{
    if(!Number.isFinite(expires)){setClock('');return;}
    const serverNow=Date.parse(serverTime || '');
    const offset=Number.isFinite(serverNow)?serverNow-Date.now():0;
    const update=()=>{
      const left=expires-Date.now()-offset;
      setClock(clockText(bankMs===undefined?left:Math.min(bankMs,left)));
    };
    update();
    const timer=setInterval(update,1000);
    return()=>clearInterval(timer);
  },[expires,serverTime,bankMs]);
  if(bankMs!==undefined){
    return <Text>{copyText('Time bank {v0}',{v0:(Number.isFinite(expires)&&clock)||clockText(bankMs)})}</Text>;
  }
  if(!Number.isFinite(expires)||!clock)return null;
  const remaining=copyText(' · {v0} remaining',{v0:clock});
  if(!compact)return <Text>{remaining}</Text>;
  return <Text testID="match-turn-clock" accessibilityLabel={remaining.trim().replace(/^·\s*/,'')}
    style={{fontSize:13,lineHeight:16,color:'#ffcf61',fontVariant:['tabular-nums']}}>{clock}</Text>;
}
