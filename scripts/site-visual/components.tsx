// Loaded only by the disposable coverage export. UI that depends on rare
// server responses is mounted with synthetic data and real application views.
import React from 'react';
import {View} from 'react-native';
import Svg,{Circle} from 'react-native-svg';
import {Context} from './src/ui/context';
import {DailySeedPage,DailySeedLeaderboardDialog,DailySeedBanner} from './src/ui/DailySeed';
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
        if(path.endsWith('/leaderboard'))return {placement_matches:5,
          you:state==='ranked'?{rank:12,matches:5}:{matches:2},
          entries:state==='ranked'?Array.from({length:12},(_,i)=>({
            rank:i+1,display_name:'Player '+(i+1),rating:1600-i*12,you:i===11,
          })):[]};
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
      {state.startsWith('seed-')?<SeedState/>:state==='boards'||state==='invalid'?<Boards/>:state==='visitors'?<Guests/>:
        state==='ranked'||state==='unranked'?<GameLeaderboard gameId="tictactoe"/>:
        state==='graphics'?<Graphics/>:state==='boundary'?<ErrorBoundary><Unavailable/></ErrorBoundary>:<>
        <DailyPanel/><JoinCodeShareCard matchId="sample"/>
        {state==='ready'&&<AIConfirmation inline cancel={()=>{}} confirm={async()=>{}} busy={false}/>}
      </>}
    </View>
  </Context.Provider>;
}

// Shared display primitives only. No game-specific rules or alternate game suite.
import {GameRenderer} from './src/game/GameRenderer';
import {GameLeaderboard} from './src/ui/Daily';
import {Chats,Calls} from './src/ui/Chats';

function Boards(){
  const cells=[{id:'a',x:48,y:62,label:'A'},{id:'b',x:150,y:62,label:'B'},{id:'c',x:100,y:140,label:'C'}];
  const board=(kind,x)=>({kind,id:kind,x,y:4,width:200,height:210,color:'#28384c',cells,links:[{from:'a',to:'c'},{from:'b',to:'c'}]});
  const scene={
    targets:[
      {id:'destination',board:'graph',position:{cell:'c'},label:'Next',
        preview:[{position:{cell:'b'},text:'1',color:'#87b260'}]},
      {id:'bridge',board:'hex',position:{x:100,y:164},label:'Line',
        hit_shape:{kind:'line',from:{x:55,y:164},to:{x:145,y:164},width:16}},
      {id:'zone',board:'hex',position:{x:100,y:102},
        hit_shape:{kind:'polygon',points:[{x:50,y:118},{x:150,y:118},{x:100,y:78}]}},
    ],
    paths:[{id:'track',points:[{x:50,y:194},{x:152,y:194},{x:165,y:183}],width:3,color:'#ffba64'}],
    pieces:[{id:'marker',type:'hexagon',board:'graph',position:{cell:'a'},text:'1',actions:['move'],move_targets:['destination']}],
    labels:[{id:'timer',x:200,y:236,text:'Clock',clock_deadline_ms:Date.now()+60000}],
    controls:[{id:'pause',kind:'button',label:'Timer',clock_deadline_ms:Date.now()+60000},
      {id:'entry',kind:'text',label:'Caption',value:'Ready'}],
  };
  const spec={format:'buildplay-ui',version:1,viewport:{width:420,height:260},
    boards:[board('hex',4),board('graph',216)],
    piece_types:{hexagon:{shape:'hex',color:'#f7bb77',width:44,height:44}},
    ui_code:'const gameUI={reduce(){return {scene:'+JSON.stringify(scene)+'}}};'};
  return <GameRenderer contextKey="components" spec={state==='invalid'?{}:spec} onMove={()=>{}}
    message={{type:'state_changed',status:'ongoing',move_count:1,my_player_index:0,acting_for_player_index:0,view:{}}}/>;
}

function Guests(){
  return <Context.Provider value={{...context,p:{...context.p,account:null}}}>
    <DailySeedPage/>
    <Chats initialRoom="" friend="" friendCode="" onCall={()=>{}} openInvite={async()=>{}}/>
    <Calls onCall={()=>{}} onMessage={()=>{}}/>
  </Context.Provider>;
}


function SeedState(){
  const date='2026-12-18';
  const actions={...context.p.actions,
    async dailySeedToday(){
      if(state==='seed-error')throw Error('Challenge unavailable');
      return {date,status:state==='seed-rejected'?'rejected':'ranked',
        result:{kind:'win',rank:2,prize_tokens:15}};
    },
    async dailySeedLeaderboard(){
      if(state==='seed-loading')return new Promise(()=>{});
      throw Error('Daily rankings unavailable');
    },
  };
  return <Context.Provider value={{...context,p:{...context.p,actions}}}>
    {state==='seed-error'?<DailySeedPage/>:state==='seed-loading'||state==='seed-failed'?
      <DailySeedLeaderboardDialog visible onClose={()=>{}}/>:
      <View style={{gap:20}}>
        {[{ranked:false},{ranked:true,cloud_pending:true},{ranked:true,yesterday:true},{ranked:true}].map((row,i)=>
          <DailySeedBanner key={i} match={{id:String(i),status:'over',cloud_pending:row.cloud_pending,
            dailySeed:{ranked:row.ranked,date:row.yesterday?'2026-12-17':date}}}/>)}
      </View>}
  </Context.Provider>;
}
