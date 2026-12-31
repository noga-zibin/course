// Loaded only by the disposable coverage export. UI that depends on rare
// server responses is mounted with synthetic data and real application views.
import React from 'react';
import {SafeAreaProvider} from 'react-native-safe-area-context';
import {View,ScrollView} from 'react-native';
import {PageContent} from './src/ui/PageLayout';
import {AccountDialog} from './src/ui/AccountDialog';
import Svg,{Circle} from 'react-native-svg';
import {Context,useApp} from './src/ui/context';
import {useMatchHistory} from './src/ui/matchHistory';
import {usePersonalTournaments} from './src/ui/PersonalTournaments';
import {DailySeedPage,DailySeedLeaderboardDialog,DailySeedBanner} from './src/ui/DailySeed';
import {DailyPanel} from './src/ui/DailyPanel';
import {ErrorBoundary} from './src/ui/ErrorBoundary';
import {TabletopGraphic} from './src/game/TabletopGraphic';
import {ReactionEmote} from './src/ui/ReactionEmote';
import {REACTION_EMOTES} from './src/core/reactions';
import {TurnClock} from './src/ui/TurnClock';
import {Copy,Row,colors} from './src/ui/components';

const state=new URLSearchParams(location.search).get('visual-case');
const context={
  expectedInviteClock:null as Record<string,number>|null,
  p:{account:state==='guest'?null:{id:'sample'},baseUrl:location.origin,network:state!=='offline',locale:'en-US',
    actions:{
      async dailySeedToday(){
        if(state==='loading')return new Promise(()=>{});
        if(state==='error')throw Error('Challenge unavailable');
        return {date:'2026-12-19',game_id:'bundled-tictactoe',game_name:'Tic-tac-toe',game_version:1,
          status:'not_played',result:null,has_cover:false,participants:25,streak:{current:0,best:3},
          seed:123,prize_pool_tokens:60,prizes:[30,20,10],attempt_match_id:null};
      },
      async dailyChallengeGame(id,version){
        // Hold the first response until the loading state is on screen.
        if(!challengeLoads++)return new Promise((_,reject)=>{
          globalThis.failChallenge=()=>reject(Error('Practice board unavailable'));
        });
        return {id,version,name:'Tic-tac-toe',allowed_player_counts:[2],
          game_logic_rules:'Make a line of three marks before your opponent.'};
      },
      async dailySeedLeaderboard(){
        return {date:'2026-12-19',game_name:'Tic-tac-toe',entries:[
          {user_id:'other',display_name:'Leo',rank:1,kind:'win',moves:5,margin:1},
          {user_id:'peer',display_name:'Ada',rank:2,kind:'win',moves:7,margin:1,is_friend:true},
        ]};
      },
      async request(_,path){
        if(path==='/users/me/daily'||path==='/me/record'){
          if(state==='loading')return new Promise(()=>{});
          if(state==='error')throw Error(path==='/users/me/daily'?'Daily progress unavailable':'Streak milestones unavailable');
          const daily={day:'2026-12-19',streak:0,lost_streak:0,best_streak:3,rewards_eligible:true,
            counted_today:false,activity:['2026-12-13','2026-12-14','2026-12-15'],
            freezes:0,max_freezes:3,freeze_price:5,token_balance:42,
            missions:[{id:'moves',target:5,progress:1,done:false,reward:3}],
            weekly_social:{target:3,progress:1,reward:30,paid:false},bonus:{done:false,paid:false,reward:4}};
          if(path==='/users/me/daily')return daily;
          return {daily,pass:{tiers:[
            {id:'three-day-streak',target:3,done:true,claimed:state==='claimed',reward_tokens:20},
            {id:'seven-day-streak',target:7,done:false,claimed:false,reward_tokens:40},
            {id:'fourteen-day-streak',target:14,done:false,claimed:false,reward_tokens:80},
            {id:'thirty-day-streak',target:30,done:false,claimed:false,reward_tokens:160},
          ]}};
        }
        if(path.endsWith('/leaderboard'))return {placement_matches:5,
          you:state==='ranked'?{rank:12,matches:5}:{matches:2},
          entries:state==='ranked'?Array.from({length:12},(_,i)=>({
            rank:i+1,display_name:'Player '+(i+1),rating:1600-i*12,you:i===11,
          })):[]};
        throw Error('Daily progress unavailable');
      },
    }},
  run:async task=>task(),openAccount:()=>{},notify:()=>{},navigate:()=>{},
};
let challengeLoads=0;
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

export default function Cases({rewardScroll}: {rewardScroll?: React.ComponentPropsWithRef<typeof ScrollView>}){
  // The full-width board can be taller than the window. Keep the panel's
  // background and padding around the countdown when the page scrolls.
  const sizing=state==='boards'?{flexGrow:1,flexShrink:0}:{flex:1};
  return <SafeAreaProvider><Context.Provider value={context}>
    <View testID="visual-case" style={{...sizing,gap:12,padding:14,backgroundColor:colors.background}}>
      {state.startsWith('platform-')?<PlatformState/>:state.startsWith('seed-')?<SeedState/>:state==='boards'||state==='invalid'?<Boards/>:state==='visitors'?<Guests/>:
        state==='ranked'||state==='unranked'?<GameLeaderboard gameId="tictactoe"/>:
        state==='graphics'?<Graphics/>:state==='boundary'?<ErrorBoundary><Unavailable/></ErrorBoundary>:
        state==='offline'?<ScrollView {...rewardScroll}><PageContent page="streak"><DailyPanel/></PageContent></ScrollView>:
        <ScrollView {...rewardScroll}><DailyPanel/></ScrollView>}
    </View>
  </Context.Provider></SafeAreaProvider>;
}

// Shared display primitives only. No game-specific rules or alternate game suite.
import {GameRenderer} from './src/game/GameRenderer';
import {GameLeaderboard} from './src/ui/Daily';
import {Chats,Calls} from './src/ui/Chats';

function Boards(){
  const svg=(body:string)=>({uri:'data:image/svg+xml;base64,'+btoa(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'+body+'</svg>')});
  const star=svg('<path d="M20 1L25 13L39 14L28 24L32 38L20 30L8 38L12 24L1 14L15 13Z" fill="#ffca62"/>');
  const background=svg('<path d="M0 0L40 40M0 40L40 0" stroke="#3f526a"/>');
  const canvas=document.createElement('canvas');
  canvas.height=canvas.width=32;
  const brush=canvas.getContext('2d')!;
  brush.fillStyle='#79eac2';
  brush.fillRect(2,13,28,6);
  brush.fillRect(13,2,6,28);
  const cells=[{id:'a',x:48,y:62,label:'A'},{id:'b',x:150,y:62,label:'B'},{id:'c',x:100,y:140,label:'C'}];
  const board=(kind,x)=>({kind,id:kind,x,y:4,width:200,height:210,color:'#28384c',cells,links:[{from:'a',to:'c'},{from:'b',to:'c'}]});
  const scene={
    targets:[
      {id:'destination',board:'graph',position:{cell:'c'},label:'Next',
        preview:[{position:{cell:'b'},asset:'star',text:'P',color:'#87b260'}]},
      {id:'bridge',board:'hex',position:{x:100,y:164},label:'Line',
        hit_shape:{kind:'line',from:{x:-45,y:0},to:{x:45,y:0},width:16}},
      {id:'badge',board:'graph',position:{x:38,y:163},asset:'star'},
      {id:'corner',board:'hex',position:{x:165,y:163},asset:'plus'},
      {id:'zone',board:'hex',position:{x:100,y:102},asset:'star',
        hit_shape:{kind:'polygon',points:[{x:-50,y:16},{x:50,y:16},{x:0,y:-24}]}},
    ],
    paths:[{id:'track',points:[{x:50,y:194},{x:152,y:194},{x:165,y:183}],width:3,color:'#ffba64'}],
    pieces:[{id:'marker',type:'hexagon',board:'graph',position:{cell:'a'},text:'1',actions:['move'],move_targets:['destination']},
      {id:'icon',type:'symbol',board:'hex',position:{cell:'a'}},
      {id:'token',type:'chip',board:'hex',position:{cell:'b'}}],
    labels:[{id:'timer',x:200,y:236,text:'Clock',clock_deadline_ms:Date.now()+60000}],
    controls:[{id:'pause',kind:'button',label:'Timer',clock_deadline_ms:Date.now()+60000},
      {id:'entry',kind:'text',label:'Caption',value:'Ready'}],
  };
  const spec={format:'buildplay-ui',version:1,viewport:{width:420,height:260},
    assets:{star,background,plus:{uri:canvas.toDataURL()}},
    boards:[{...board('hex',4),background_asset:'background'},board('graph',216)],
    piece_types:{hexagon:{shape:'hex',action_outline:'ellipse',color:'#f7bb77',width:44,height:44},
      symbol:{shape:'image',asset:'plus',width:30,height:30},
      chip:{shape:'counter',asset:'star',width:38,height:38}},
    ui_code:'const gameUI={reduce(){return {scene:'+JSON.stringify(scene)+'}}};'};
  return <GameRenderer contextKey="components" spec={state==='invalid'?{}:spec} onMove={()=>{}}
    message={{type:'state_changed',status:'ongoing',move_count:1,my_player_index:0,acting_for_player_index:0,view:{}}}/>;
}

function Guests(){
  return <Context.Provider value={{...context,p:{...context.p,account:null}}}>
    <PageContent page="daily-seed"><DailySeedPage/></PageContent>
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
        result:state==='seed-rejected'?null:{kind:'win',rank:2,prize_tokens:0}};
    },
    async dailySeedLeaderboard(){
      if(state==='seed-loading')return new Promise(()=>{});
      throw Error('Daily rankings unavailable');
    },
  };
  return <Context.Provider value={{...context,p:{...context.p,actions}}}>
    {state==='seed-error'?<PageContent page="daily-seed"><DailySeedPage/></PageContent>:state==='seed-loading'||state==='seed-failed'?
      <DailySeedLeaderboardDialog visible onClose={()=>{}}/>:
      <View style={{gap:20}}>
        {[{ranked:false},{ranked:true,cloud_pending:true},{ranked:true,yesterday:true},{ranked:true}].map((row,i)=>
          <DailySeedBanner key={i} match={{id:String(i),status:'over',cloud_pending:row.cloud_pending,
            dailySeed:{ranked:row.ranked,date:row.yesterday?'2026-12-17':date}}}/>)}
      </View>}
  </Context.Provider>;
}

import {Build,Approvals} from './src/ui/Build';
import {Store} from './src/ui/Store';
import {Catalog,GameDetail,Matches} from './src/ui/screens';
import {CatalogViewport} from './src/ui/catalog-viewport';
import {MatchStage} from './src/ui/MatchStage';

// Use the production controller for every board so that new history
// actions and move previews are also present in the visual harness.
function FixtureBoard({detailsOpen=false,historyError=false}){
  const {p}=useApp();
  const history=useMatchHistory(p);
  return <MatchStage detailsOpen={detailsOpen} onCloseDetails={()=>{}} openChat={()=>{}} closeChat={()=>{}} onCloseMenu={()=>{}}
    history={historyError?{...history,error:'Could not load move history.'}:history}/>;
}
import {MatchReactions} from './src/ui/MatchReactions';

// Exercise system messages that normally need another player, a pending
// account change or a second device. All data stays in the local page.
function PlatformState(){
  const mode=state.slice('platform-'.length);
  const [picker,setPicker]=React.useState(mode==='picker');
  const [hasMore,setHasMore]=React.useState(mode==='more');
  const [handedOff,setHandedOff]=React.useState(false);
  const match={
    id:'sample',created_at:new Date(Date.now()-60000).toISOString(),game_id:'bundled-tictactoe',game_version:1,status:mode==='declined'?'over':'ongoing',
    owner_user_id:'sample',match_kind:mode==='handoff'||mode==='picker'?'pass_and_play':'multiplayer',
    players:['Sam','Ada'].map((name,i)=>({name,user_id:i?'peer':'sample',kind:'human',player_index:i})),
    turn_of_player_indices:[1],awaitingHandoff:mode==='handoff',localMode:mode==='handoff'?'pass':undefined,
    end_reason:mode==='declined'?'rematch_declined':null,
    recent_reactions:mode==='reactions'?['🐶','love','unknown'].map((emote,i)=>({
      id:String(i),emote,sender_user_id:i?'peer':'sample',sender_name:'Ada',created_at:new Date().toISOString(),
    })):[],
  };
  const matchDeletion=({
    deleting:{running:true,total:5,done:3},failed:{deleted:3,failures:2},
    partial:{deleted:1,failures:1},'one-failure':{deleted:2,failures:1},'one-success':{deleted:1,failures:2},
  })[mode]??null;
  const remaining=matchDeletion?.running?matchDeletion.total-matchDeletion.done:matchDeletion?.failures??0;
  const myMatches=Array.from({length:remaining},(_,i)=>({
    ...match,id:'remaining-'+i,move_count:2+i*2,turn_of_player_indices:[0],
    players:[match.players[0],{...match.players[1],name:i?'Lee':'Ada',user_id:'peer-'+i}],
  }));
  if(mode==='more'&&!hasMore)myMatches.push({...match,move_count:3});
  const p={...context.p,notifications:[],myMatches,localMatches:[],profiles:{},selectedMatch:match,
    games:[],savedGames:[],recentGames:[],popularGames:[],conflicts:{},cursors:{myMatches:hasMore?'cursor':null},
    matchIndexReady:true,
    blockedReactionMatchIds:[],sendingMoveIds:mode==='sending'?[match.id]:[],retryingMatchIds:[],creatingMatchIds:[],replayIndex:null,
    account:mode.startsWith('guest')?null:context.p.account,
    matchDeletion,
    actions:{...context.p.actions,presentationMessage:()=>null,localTurnFeedback:()=>handedOff?null:'Turn complete',
      async loadMore(key){
        if(key!=='myMatches'||!hasMore)throw Error('Unexpected next page');
        setHasMore(false);
      },
      dismissLocalTurnFeedback:()=>setHandedOff(true),dismissMatchDeletion:()=>{}},
  };
  if(mode.startsWith('looks-'))return <Looks page={Number(mode.slice(6))}/>;
  if(mode.startsWith('saved-'))return <SavedCases mode={mode.slice(6)} p={p} match={match}/>;
  // Match the Portal page so a focused dialog input does not swallow action taps.
  if(mode.startsWith('edge-'))return <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{gap:16}}>
    <EdgeState mode={mode.slice(5)} p={p} match={match}/>
  </ScrollView>;
  if(mode.startsWith('chat-'))return <ChatState mode={mode} p={p} match={match}/>;
  return <Context.Provider value={{...context,p}}>
    {mode==='guest-store'?<PageContent page="store"><Store/></PageContent>:mode==='guest-build'?
      <PageContent page="build"><Build selected="" onSelect={()=>{}} readable={false} onGame={()=>{}}/></PageContent>:
      mode==='guest-approvals'?<PageContent page="approvals"><Approvals selected="" onSelect={()=>{}}/></PageContent>:
      p.matchDeletion||mode==='guest-matches'||mode==='more'?<ScrollView>
        <PageContent page="matches"><FixtureMatches/></PageContent>
      </ScrollView>:
      mode==='picker'||mode==='reactions'?<MatchReactions match={match}
        openChat={()=>setPicker(true)} closeChat={()=>setPicker(false)}>
        {(overlay,actions)=><>{picker&&actions}{overlay}</>}
      </MatchReactions>:
      <FixtureBoard historyError={mode==='history'}/>}
  </Context.Provider>;
}

function FixtureMatches(){
  const {p}=useApp();
  const tournaments=usePersonalTournaments(p,false,true);
  return <Matches tournaments={tournaments} onOpenCode={async()=>{}}/>;
}

function SavedCases({mode,p,match}){
  const viewport=React.useMemo(()=>new CatalogViewport(()=>null),[]);
  const [more,setMore]=React.useState(true);
  const pendingRecord=React.useRef(null);
  const [removed,setRemoved]=React.useState(false);
  const local={...match,id:'local',match_kind:'computer',localMode:'computer',move_count:5,
    players:[match.players[0],{player_index:1,name:'Computer',kind:'computer'}],
    status:'over',end_reason:'finished',outcome:{kind:'win',winner_indices:[0]},
    dailySeed:{ranked:false,date:'2026-12-18'},cloud_pending:mode==='remove'||mode==='result-pending',
    invite_code:mode==='result'?'abcd':null};
  const [online,setOnline]=React.useState(true);
  React.useEffect(()=>{
    if(typeof document==='undefined'||typeof window.addEventListener!=='function')return;
    const update=()=>setOnline(navigator.onLine);
    window.addEventListener('offline',update);
    window.addEventListener('online',update);
    return ()=>{
      window.removeEventListener('offline',update);
      window.removeEventListener('online',update);
    };
  },[]);
  const free=mode==='free'||mode==='mixed'||mode==='random-lobby';
  const lobby=mode==='random-lobby'||mode==='lobbies';
  const multiplayer=mode==='leave'||mode==='free'||lobby;
  const cloud={...match,move_count:lobby?0:3,bet_per_player:free?0:5,token_pot:free?0:10,
    ...(lobby?{status:'waiting_for_players',turn_of_player_indices:null,target_player_count:2}:{}),
    // The second player starts this match immediately. The random queue
    // has no opponent or stakes while the first player is waiting.
    ...(mode==='random-lobby'?{random_opponent:true,players:[match.players[0]]}:{}),
  };
  const community=mode==='community-turn'||mode==='community-waiting';
  const communitySeat=mode==='community-turn'?0:1;
  const communityCanMove=community&&communitySeat===0;
  // Keep the board behind Match details in the same turn as the dialog.
  const selectedMatch=community
    ?{...match,owner_user_id:'',community_match:true,community_player_index:communitySeat,
      target_player_count:2,move_count:0,turn_of_player_indices:[0],
      players:match.players.map(player=>({...player,user_id:null,player_id:`sample:seat:${player.player_index}`,
        name:`Player ${player.player_index+1}`}))}
    :mode==='payout'
    ?{...cloud,status:'over',move_count:5,turn_of_player_indices:null,token_payouts:{0:10},outcome:local.outcome,end_reason:'finished'}
    :mode==='timer'
      ?{...cloud,server_time:'2030-01-01T12:00:00Z',turn_deadline:'2030-01-01T12:03:00Z'}
      :local;
  const actions={...p.actions,
    presentationHistory:()=>[],
    presentationMessage:()=>({type:'state_changed',status:selectedMatch.status,move_count:selectedMatch.move_count,
      my_player_index:community?communitySeat:0,acting_for_player_index:communityCanMove?communitySeat:null,
      players:community?selectedMatch.players:undefined,
      view:community
        // The bundled game uses the viewer's legal moves to render its targets.
        ?{board:Array(9).fill(-1),turn:0,winner:-1,over:false,
          legal:communityCanMove?Array.from({length:9},(_,cell)=>({cell})):[]}
        :mode==='timer'
        ?{board:[0,0,-1,1,-1,-1,-1,-1,-1],turn:1,winner:-1,over:false}
        :{board:[0,0,0,1,1,-1,-1,-1,-1],winner:0,over:true}}),
    async request(method,path){
      if(method==='GET'&&path==='/me/record')return {user_id:'sample',display_name:'Sam',
        wins:1,losses:0,draws:0,win_rate:1,matches_played:1,tokens_earned:2,
        played_games:[{game_id:match.game_id,wins:1,losses:0,draws:0,matches:1}]};
      if(method==='GET'&&path==='/matches/sample')return cloud;
      if(method==='POST'&&path==='/matches/sample/maybeLeave')return {...cloud,pending_leave_payout:3};
      throw Error('Unexpected match request');
    },
    async loadMatchRow(section){
      if(mode!=='record'||section!=='finished'||!more)throw Error('Unexpected record page');
      // PageBoundary starts fetching as soon as the row approaches the
      // viewport. Hold that page until the real Load more action joins it.
      if(!pendingRecord.current){
        return new Promise(resolve=>{
          pendingRecord.current=resolve;
          globalThis.visualRecordPending=true;
        });
      }
      pendingRecord.current();
      pendingRecord.current=null;
      globalThis.visualRecordPending=false;
      setMore(false);
    },
    async deleteSelectedMatches(targets){
      if(targets.length!==1 || targets[0].match.id!==local.id)throw Error('Unexpected selection');
      setRemoved(true);
    },
    async leaveMatch(){throw Error('Unable to leave this match.')},
    async removeSavedMatch(){throw Error('Unable to remove this copy.')},
  };
  const guest=mode==='welcome';
  const game={...require('./src/core/bundled-tictactoe.json'),id:match.game_id,version:1};
  // The guest joined a host who is still waiting for a third player.
  // The bundled two-seat game would already have started at that point.
  const joinedGame={id:'sample-multiplayer',version:1,name:'Sample multiplayer game',allowed_player_counts:[2,3]};
  const record=mode==='record';
  const store={...p,game,games:mode==='lobbies'?[game,joinedGame]:[game],actions,network:online&&!guest,account:guest?null:p.account,
    matchIndexReady:mode!=='local-loading',
    cursors:{myMatches:null},
    ...(record?{matchCursors:{finished:more?'older':null}}:{}),
    presentation:{showSearch:false},gameCategories:[],popularGames:[game],catalogRowsReady:true,
    myMatches:mode==='lobbies'?[
      {...cloud,id:'hosted',random_opponent:false,players:[match.players[0]],token_pot:5},
      {...cloud,id:'joined',game_id:joinedGame.id,random_opponent:false,owner_user_id:'peer',target_player_count:3,
        players:[{...match.players[1],player_index:0},{...match.players[0],player_index:1}]},
    ]:multiplayer||mode==='mixed'?[cloud]:record&&!more?[{...cloud,status:'over',bet_per_player:0,
      outcome:{kind:'win',winner_indices:[0]},end_reason:'finished'}]:[],
    matchDeletion:removed?{deleted:1,failures:0}:null,
    localMatches:multiplayer||record||removed?[]:[local],
    selectedMatch};
  if(mode==='version'){
    store.game=null;
    store.selectedMatch=cloud;
    actions.presentationMessage=()=>null;
    store.sendingMoveIds=[];
  }
  // The confirmation dialogs display the failure inline. Consume only
  // the two simulated rejections, as the app's global task runner would.
  const run=async task=>{
    try{return await task();}
    catch(error){
      if(!['Unable to leave this match.','Unable to remove this copy.'].includes(error.message))throw error;
    }
  };
  const showBoard=community||['result','result-pending','payout','timer','version'].includes(mode);
  return <Context.Provider value={{...context,p:store,run}}>
    {showBoard?
      <FixtureBoard detailsOpen={mode==='payout'||mode==='timer'}/>:
      <ScrollView><PageContent page={guest?'games':record?'record':'matches'}>
        {guest?<Catalog viewport={viewport}/>:record?<PlayerRecord/>:<FixtureMatches/>}
      </PageContent></ScrollView>}
  </Context.Provider>;
}

function ChatState({mode,p,match}){
  const restricted=mode==='chat-restricted-group';
  const room={id:'a'.repeat(64),members:{sample:'Sam',peer:'Ada',...(restricted?{other:'Leo'}:{})},
    title:restricted?'Weekend friends':''};
  // The transcript looks up a match by its complete roster.
  const chatMatch=restricted?{...match,players:Object.entries(room.members).map(([user_id,name],player_index)=>
    ({user_id,name,player_index,kind:'human'}))}:match;
  const peers=React.useRef({peer:false,other:true});
  const reaction=React.useRef({stamp:0,text:''});
  const guest=mode==='chat-guest'||mode==='chat-guest-match';
  const roster=mode==='chat-roster';
  const [failed,setFailed]=React.useState(true);
  const [fullscreen,setFullscreen]=React.useState(false);
  const actions=React.useMemo(()=>({
    async sendMatchReaction(id,emoji){
      if(!restricted||id!==match.id||emoji!=='🐶')throw Error('Unexpected match reaction');
      // The service delivers preset animal reactions as chat messages.
      reaction.current={stamp:Date.now(),text:emoji};
      return true;
    },
    async messengerRequest(method,path,body){
      if(restricted){
        if(method==='POST'&&path==='/messenger/rooms')return room;
        if(method==='PUT'&&path.endsWith('/consent')){
          peers.current={...peers.current,[body.peer]:body.allowed};
          return {};
        }
        if(path.startsWith('/messenger/rooms/'+room.id)){
          const after=Number(new URL(path,location.origin).searchParams.get('after'));
          const items=reaction.current.stamp>after
            ?[{...reaction.current,id:'reaction',sender:'sample',room,kind:'text',status:'sent'}]:[];
          return {items,older:null,room,communication:{allowed:false,peers:peers.current}};
        }
      }
      if(mode==='chat-calls-error')throw Error('Call history unavailable');
      if(path.startsWith('/v2/')){
        await window.releaseVisualSuggestions?.();
        throw Error('Game suggestions unavailable');
      }
      if(path==='/messenger/rooms'&&roster)return new Promise(()=>{});
      if(path.endsWith('/info'))return room;
      if(path.startsWith('/users?'))return [{id:'peer',display_name:'Ada'}];
      return {items:[],older:null,room};
    },
    removeChatDraft:async()=>setFailed(false),
  }),[mode]);
  const value={...context,p:{...p,account:guest?null:p.account,actions,selectedMatch:chatMatch,myMatches:[chatMatch],
    attentionCounts:mode==='chat-missed'?{calls:2}:p.attentionCounts,
    chatDrafts:mode==='chat-draft'&&failed?[{id:'retry',room:room.id,stamp:Date.now(),
      text:'Saved reply',error:'Attachment is no longer available.'}]:[]},
    callGame:mode==='chat-games'?{room:room.id,ready:false}:undefined};
  return <Context.Provider value={value}>
    {mode==='chat-calls-error'?<Calls onCall={()=>{}} onMessage={()=>{}}/>:
      <Chats fill initialRoom={mode==='chat-games'||mode==='chat-draft'?room.id:''}
        pickGame={mode==='chat-games'?1:0} friend="" friendCode="" onCall={()=>{}} openInvite={async()=>{}}
        menu={guest?{open:()=>{},expanded:false}:undefined}
        matchReactionId={restricted?match.id:undefined}
        initialMembers={restricted||roster?JSON.stringify(Object.keys(room.members)):undefined}
        matchNavigation={restricted||roster||mode==='chat-guest-match'?{
          close:()=>{},actions:null,compact:false,fullscreen,toggleFullscreen:()=>setFullscreen(current=>!current),
        }:undefined}/>}
  </Context.Provider>;
}

import {Record as PlayerRecord} from './src/ui/Record';
import {Leaderboard} from './src/ui/Leaderboard';
import {DailyMissions} from './src/ui/Daily';
import {GameVoteCard} from './src/ui/GameVote';
import {AccountDeletionBanner} from './src/ui/AccountDeletion';
import {BuildSharingSettings} from './src/ui/AIConsent';
import {AutomaticSettings} from './src/ui/AutomaticReports';
import {NotificationPreferences,NotificationInbox} from './src/ui/Notifications';
import {Analytics} from './src/ui/Analytics';

// Exercise the real guest consent flow against the shared browser adapter.
// Seed the previous choice before mounting and reject one read or write.
function GuestReportSettings({base}){
  const [ready,setReady]=React.useState(false);
  React.useEffect(()=>{
    const storage=globalThis.BuildPlayStorage;
    const key='buildplay.automatic-consent.v1.'+JSON.stringify([base,null]);
    const {getItem,setItem}=storage;
    let active=true;
    const failRead=new URLSearchParams(location.search).get('fault')==='read';
    void setItem(key,failRead?'deny':'allow:visual').then(()=>{
      if(!active)return;
      if(failRead){
        storage.getItem=async name=>{
          if(name!==key)return getItem(name);
          storage.getItem=getItem;
          throw new Error('Cannot read guest preferences');
        };
      }else{
        storage.setItem=async(name,value)=>{
          if(name!==key)return setItem(name,value);
          storage.setItem=setItem;
          throw new Error('Cannot save guest preferences');
        };
      }
      setReady(true);
    });
    return ()=>{active=false;storage.getItem=getItem;storage.setItem=setItem;};
  },[base]);
  return ready?<AutomaticSettings base={base} account={null}/>:null;
}

function EdgeState({mode,p,match}){
  const pending=()=>new Promise(()=>{});
  const [notificationCursor,setNotificationCursor]=React.useState(mode==='inbox'?'next':null);
  const storedBytes=React.useRef(1250000);
  const actions={...p.actions,
    async refreshNotifications(more){
      if(mode!=='inbox'||!more)throw Error('Unexpected notification request');
      globalThis.visualNotificationsPending=true;
      await new Promise<void>(resolve=>{globalThis.finishVisualNotifications=resolve;});
      globalThis.visualNotificationsPending=false;
      setNotificationCursor(null);
    },
    deviceStorageBytes:async()=>storedBytes.current,
    async clearDownloads(){storedBytes.current=250000;return storedBytes.current;},
    refreshAttentionCounts:async()=>{},
    dailySeedToday:pending,
    // New players start at 1500. Matchmaking uses inclusive 100-point bands.
    matchmakingBracket:async()=>({lower:1500,upper:1599}),
    async createMatch(request){
      // Only the paid invitation should produce the expected balance error.
      // The native keyboard journey submits both edited fields in one request.
      if(mode!=='stakes'||request.game_id!==match.game_id||request.match_kind!=='multiplayer'||request.target_player_count!==2||
          request.bet_per_player!==5)throw Error('Expected a two-player invitation at five tokens per player.');
      const clock=context.expectedInviteClock;
      if(clock){
        if(request.turn_seconds!==undefined||Object.entries(clock).some(([key,value])=>request.timing?.[key]!==value)){
          throw Error('The invitation did not submit the edited clock settings.');
        }
      }else if(request.timing!==undefined||request.turn_seconds!==null){
        throw Error('Expected an invitation without a clock.');
      }
      throw Error('Not enough tokens to create a match.');
    },

    resolveLink:async action=>{
      if(action!=='switch')throw Error('Unexpected account decision');
      throw Error('Could not switch accounts.');
    },
    unlinkLogin:async()=>{throw Error('Could not unlink this login.')},
    updateProfile:async()=>{throw Error('Could not update this profile.')},

    cancelAccountDeletion:async()=>{throw Error('Could not cancel account deletion.')},
    messengerRequest:async()=>[],
    listPreviousOpponents:async()=>[{user_id:'third',display_name:'Tara',rating:1360,is_friend:true,invited:true}],
    async analyticsRequest(_,query){
      if(mode==='analytics-loading')return pending();
      const params=new URLSearchParams(query);
      const countries=['US','CA','GB','JP','NZ','FR','IT','AR','ES','DE','IN'];
      const labels=params.get('dimension')==='country'?countries:['all'];
      const start=Number(params.get('start')),end=Number(params.get('end'));
      const step=60,samples=end-start+1;
      return {step,start,end,samples,warming:false,series:labels.map((label,i)=>{
        const points=Array.from({length:Math.ceil(samples/step)},(_,hour)=>20-i+(hour*7+i)%5);
        return {label,unique:40-i,points,total:points.reduce((sum,value)=>sum+value*step,0)};
      })};
    },
    async request(method,path,body){
      if(method==='GET'&&path==='/me/avatar')return {catalog:[
        {picture_url:'/static/avatars/shop/ant.png',owned:true,selected:true},
        {picture_url:'/static/avatars/shop/bat.png',owned:true,selected:false},
      ]};
      if(mode==='visitor'&&path.startsWith('/leaderboard?')){
        await window.releaseVisualRankings?.();
        return {entries:[]};
      }
      if(mode==='unavailable'&&!window.visualShopRecovered)throw Error('Shop temporarily unavailable.');
      if(mode==='store-rewards-unavailable'||mode==='unavailable'){
        switch(path){
          case '/store/cosmetics': return [];
          case '/users/me/store': return {token_balance:42,owned_cosmetic_ids:[],equipped_cosmetic_ids:[]};
          case '/users/sample': return {display_name:'Sam',picture_url:''};
          default: throw Error('Could not read '+path);
        }
      }
      if(path==='/users/me/daily')return {day:'2026-12-19',rewards_eligible:true,streak:6,
        activity:Array.from({length:6},(_,i)=>'2026-12-'+(i+(mode==='counted'?14:13))),
        counted_today:mode==='counted',lost_streak:0,best_streak:8,freezes:1,max_freezes:2,
        missions:[{id:'moves',target:5,progress:mode==='counted'?5:2,done:mode==='counted',reward:3}],
        weekly_social:{target:3,progress:mode==='counted'?3:1,reward:30,paid:mode==='counted'},
        bonus:{done:mode==='counted',paid:mode==='counted',reward:4},
        token_balance:42,freeze_price:10};
      if(path.endsWith('/vote'))return {game_id:match.game_id,my_vote:body?.vote??null,ratings:10,percent_up:90};
      return pending();
    },
  };
  const scheduled=mode.startsWith('undo');
  const identity={...p.account,display_name:'Sam',
    linked:mode==='switch'?[]:[{kind:'email',identifier:'sam@example.test'}]};
  const account=mode==='visitor'||mode==='region'?null:scheduled?{...p.account,
    deletion_scheduled_at:new Date(Date.now()+(mode==='undo-expired'?-1:1)*3600000).toISOString()}:identity;
  const stake=mode==='rematch'?5:0;
  const waiting={...match,invite_code:'abcd',move_count:0,status:'waiting_for_players',
    target_player_count:mode==='roster'?3:2,turn_seconds:60,turn_of_player_indices:null,
    random_opponent:mode==='random',awaiting_rematch_confirmation:mode==='rematch',
    bet_per_player:stake,token_pot:stake,pending:mode==='pending'?1:0,
    players:mode==='roster'?match.players:mode==='pending'?[match.players[0],{...match.players[1],active:false}]:match.players.slice(0,1)};
  const value={...context,openMatch:async()=>{},notificationDelivery:{busy:mode==='permissions',status:{permission:'denied'}},
    // AccountDialog looks up the active language by its Portal code.
    p:{...p,locale:['edit','unlink'].includes(mode)?'en':p.locale,actions,account,accounts:[],authConfig:{phone_login_enabled:true,phone_call_enabled:mode==='region'},game:mode==='roster'?
        {name:'Sample multiplayer game',allowed_player_counts:[2,3]}:
        {...require('./src/core/bundled-tictactoe.json'),
        tutorial_text:'Place three marks in a row.'},
      pendingLink:mode==='switch'?{display_name:'Morgan',token_balance:25}:null,
      selectedGame:{...require('./src/core/bundled-tictactoe.json'),server_code:undefined},
      notificationCursor,selectedMatch:waiting,network:mode!=='undo-offline'&&mode!=='download'}};
  return <Context.Provider value={value}>
    {['download','stakes'].includes(mode)?<GameDetail viewportHeight={window.innerHeight}/>:
      mode==='approvals-list'?<PageContent page="approvals"><Approvals selected="" onSelect={()=>{}}/></PageContent>:
      mode.startsWith('approvals-')?<Approvals selected="sample" onSelect={()=>{}}/>:
      ['switch','unlink','edit','region'].includes(mode)?<AccountDialog visible onClose={()=>{}}/>:
      ['unavailable','store-rewards-unavailable'].includes(mode)?<PageContent page="store"><Store/></PageContent>:scheduled?<AccountDeletionBanner/>:
      mode==='visitor'||mode==='records'?<><PageContent page="record"><PlayerRecord/></PageContent>
        <PageContent page="leaderboard"><Leaderboard/></PageContent></>:
      mode==='seed'?<PageContent page="daily-seed"><DailySeedPage/></PageContent>:
      mode==='counted'||mode==='streak'?<DailyMissions onBalanceChanged={()=>{}}/>:
      mode==='entry'?<PageContent page="matches"><FixtureMatches/></PageContent>:
      mode==='rating'?<GameVoteCard gameTitle="Tic-tac-toe" match={{...match,status:'over',end_reason:'finished'}}/>:
      mode==='guest-reports'?<GuestReportSettings base={p.baseUrl}/>:
      mode.startsWith('sharing')?<BuildSharingSettings base={p.baseUrl} account={p.account}/>:
      mode==='permissions'?<NotificationPreferences/>:
      mode==='inbox'?<NotificationInbox visible onClose={()=>{}} onOpen={async()=>{}}/>:
      mode.startsWith('analytics')?<PageContent page="analytics"><Analytics/></PageContent>:
      <FixtureBoard/>}
  </Context.Provider>;
}

import {PlayerIdentity} from './src/ui/PlayerIdentity';

function Looks({page}){
  const frames=Object.keys(require('./assets/frames/fit.json'));
  const backgrounds=require('./visual-backgrounds.json');
  const effects=['sunset','arcade','pulse','royal','aurora','inferno','cosmic','moonstone','opal','rose-quartz','jade','frosted',
    'serif','rounded','shadow','signature','typewriter','spaced','outline','glow','neon','electric'];
  const colors=['#ff7a45','#4fd1c5','#b794f4'];
  // Exercise the same public appearance contract used by the chat header.
  return <View testID="public-looks" style={{gap:10,maxWidth:420}}>
    {frames.slice(page*5,page*5+5).map((frame,i)=>{
      const index=page*5+i;
      const animal=['ant','bat','bee','butterfly','canary'][i];
      const profile={picture_url:'/static/avatars/shop/'+animal+'.png',frame:'frame-'+frame,
        background:'/static/backgrounds/'+backgrounds[index].file,
        name_effect:effects[index]?'effect-'+effects[index]:undefined,name_color:colors[index-effects.length]};
      return <PlayerIdentity key={frame} profile={profile} label={['Morgan','Ada','Joëlle','ימין','Aiko 🦋'][i]} size={58}>
        <Copy small>{backgrounds[index].name}</Copy>
      </PlayerIdentity>;
    })}
  </View>;
}
