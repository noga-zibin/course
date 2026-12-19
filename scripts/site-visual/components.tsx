// Loaded only by the disposable coverage export. UI that depends on rare
// server responses is mounted with synthetic data and real application views.
import React from 'react';
import {View} from 'react-native';
import Svg,{Circle} from 'react-native-svg';
import {Context} from './src/ui/context';
import {DailyPanel} from './src/ui/DailyPanel';
import {JoinCodeShareCard} from './src/ui/JoinCode';
import {ErrorBoundary} from './src/ui/ErrorBoundary';
import {TabletopGraphic} from './src/game/TabletopGraphic';
import {ReactionEmote} from './src/ui/ReactionEmote';
import {REACTION_EMOTES} from './src/core/reactions';
import {TurnClock} from './src/ui/TurnClock';
import {Copy,Row,colors} from './src/ui/components';
import {AIConfirmation} from './src/ui/AIConsent';

const state=new URLSearchParams(location.search).get('visual-case');
const context={
  p:{account:state==='guest'?null:{id:'sample'},baseUrl:location.origin,network:state!=='offline',locale:'en-US',
    actions:{
      async dailyPanel(){
        if(state==='loading')return new Promise(()=>{});
        if(state==='offline'||state==='error')throw Error('Daily progress unavailable');
        return {token_balance:42,daily_grant:{can_claim:state==='ready',amount:10},
          challenges:[{id:'one',name:'Make a move',progress:1,target:1,completed:true},
            {id:'two',name:'Finish two games',progress:1,target:2,reward:3}]};
      },
      async request(_,path){
        if(!path.endsWith('/join-code')||state==='error')throw Error('Code unavailable');
        return {code:state==='ready'?'ABC123YZ':null,expires_at:'2099-12-01T21:00:00Z'};
      },
    }},
  run:async task=>task(),openAccount:()=>{},notify:()=>{},
};
function Unavailable(){throw Error('Simulated rendering failure');}

const pieces=[
  ...[1,2,3,4,5,6].map(die_value=>['dice',{die_value}]),['dice',{text:'?'}],
  ['counter',{count:3}],['card_pile',{count:0}],['card_pile',{count:36}],
  ['card',{text:'10♥'}],['card',{text:'A♣'}],['card',{text:'Pass'}],['card',{face:'back'}],
  ['card_pile',{count:4},<Circle r={13} fill="#4c238e"/>],
];
function Graphics(){
  return <>
    <Row>{REACTION_EMOTES.map(id=><ReactionEmote key={id} emote={id}/>)}</Row>
    <Row>{pieces.map(([shape,piece,artwork],i)=>
      <Svg key={i} width={64} height={82} viewBox="-32 -41 64 82">
        <TabletopGraphic piece={piece} type={{shape}} artwork={artwork} width={56}
          height={shape.startsWith('card')?74:56}/>
      </Svg>)}</Row>
    <Copy>Turn<TurnClock deadline="2030-01-01T00:01:30Z" serverTime="2030-01-01T00:00:00Z"/></Copy>
  </>;
}

export default function Cases(){
  return <Context.Provider value={context}>
    <View testID="visual-case" style={{flex:1,gap:12,padding:14,backgroundColor:colors.background}}>
      {state==='graphics'?<Graphics/>:state==='boundary'?<ErrorBoundary><Unavailable/></ErrorBoundary>:<>
        <DailyPanel/><JoinCodeShareCard matchId="sample"/>
        {state==='ready'&&<AIConfirmation inline cancel={()=>{}} confirm={async()=>{}} busy={false}/>}
      </>}
    </View>
  </Context.Provider>;
}
