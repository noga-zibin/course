// In-memory service results shared by all three UI runtimes.
import {SHOP_COLLECTIONS} from './src/ui/shop-collections';
import backgrounds from './visual-backgrounds.json';
import animals from './animals.json';
import starter from './src/core/bundled-tictactoe.json';
export const id='f'.repeat(32);
const now=new Date();
const at=now.toISOString();
const summary={id,title:'Board feedback',state:'closed',game_id:'tictactoe',game_name:'Tic-tac-toe',created_at:at,updated_at:at};
const room={id:'a'.repeat(64),members:{sample:'Sam',peer:'Ada'},title:''};
const group={id:'b'.repeat(64),members:{...room.members,bea:'Bea'},title:'Weekend players'};
const users=[{id:'peer',name:'Ada',is_friend:true,picture_url:animals.ant,frame:'frame-tide',name_effect:'effect-sunset'},
  {id:'bea',name:'Bea',picture_url:animals.bee},{id:'other',name:'Leo',blocked:true}];
const person=users.map(user=>({...user,display_name:user.name}));
const activity=(room,minutes,text,sender='peer',kind='text')=>({
  id:'message'+minutes,room,sender,text,kind,stamp:now.getTime()-minutes*60000,status:'read',
});
// The fixture owns and wears Bat. Ant is still available both as a
// milestone and for purchase in the preview and checkout scenarios.
const pass={claimed:1,total:4,tiers:[
  {id:'ten-wins',name:'Win 10 games',target:10,progress:10,done:true,claimed:false,reward_tokens:0,reward_item_id:'avatar-ant',reward_name:'Ant'},
  {id:'ten-games',name:'Play 10 different games',target:10,progress:10,done:true,claimed:false,reward_tokens:0,reward_item_id:'frame-tide',reward_name:'Tide'},
  {id:'three-day-streak',name:'Reach a 3-day streak',target:3,progress:3,done:true,claimed:true,reward_tokens:0,reward_item_id:'avatar-bat',reward_name:'Bat'},
  {id:'seven-day-streak',name:'Reach a 7-day streak',target:7,progress:6,done:false,claimed:false,reward_tokens:0,reward_item_id:'avatar-bee',reward_name:'Bee'},
]};
const badges=[
  {id:'first-match',category:'matches',target:1,progress:1,done:true,claimed:true,reward_tokens:5},
  {id:'first-win',category:'wins',target:1,progress:1,done:true,claimed:false,reward_tokens:5},
  {id:'five-wins',category:'wins',target:5,progress:2,done:false,claimed:false,reward_tokens:15},
].map(row=>({...row,reward_name:'+'+row.reward_tokens+' tokens',reward_item_id:''}));
const daily={day:at.slice(0,10),streak:0,best_streak:11,counted_today:false,freezes:1,max_freezes:3,
  freeze_price:5,lost_streak:8,revive_until:at.slice(0,10),revive_price:10,missions:['moves','games','computer_finish','people_finish','challenge_finish'].map((id,i)=>({
    id,target:[5,2,1,1,1][i],reward:i===3?1:0,done:i<2,progress:i===0?5:i===1?2:0,
  })),weekly_social:{target:3,progress:2,reward:30,paid:false},token_balance:50,rewards_eligible:true,bonus:{reward:2,done:false,paid:false}};
const played={game_id:'bundled-tictactoe',game_name:starter.name,wins:2,losses:1,draws:1,matches:4};
export function services(state){
  const active=state==='group'?group:room;
  const calls=[activity(group,50,'','sample','audio'),activity(room,21,'','peer','video')];
  // The selected inbox row and the open conversation must end at the same
  // message, including its author, timestamp and receipt identity.
  const directLatest=activity(room,7,'Good morning');
  const groupLatest=activity(group,4,'Who wants to play?','bea');
  const feed=[directLatest,groupLatest];
  const messages=[activity(active,1500,'How about a game?'),activity(active,60,'Yes, I can play today.','sample'),
    activity(active,10,'Great!'),active===group?groupLatest:directLatest];
  const result={kind:'win',rank:2,margin:1,moves:7,prize_tokens:0};
  // A ranked result must have a corresponding row. Only a finalized
  // board has paid prizes, and the previous day has its own date.
  const standings=[
    {...result,user_id:'peer',display_name:'Ada',rank:1,moves:5,is_caller:false,is_friend:true},
    {...result,user_id:'sample',display_name:'Sam',is_caller:true},
    {...result,user_id:'bea',display_name:'Bea',rank:3,moves:9,is_caller:false},
    ...Array.from({length:22},(_,i)=>({kind:'draw',margin:0,moves:9,rank:4,
      user_id:'player-'+i,display_name:'Player '+(i+4),is_caller:false,prize_tokens:0})),
  ];
  const date='2026-12-19';
  const status=state.startsWith('today-')?state.slice(6):'not_played';
  return {
    async reviewSubmit(){
      if(state.endsWith('-failed'))throw Error('Unable to send. Please try again.');
      return state.endsWith('-queued')?null:{id:'sample-123'};
    },
    // This bundled challenge has no cover asset on the fixture server.
    dailySeedToday:async()=>({date,game_id:'bundled-tictactoe',game_version:1,game_name:starter.name,has_cover:false,
      seed:123,prize_pool_tokens:60,prizes:[30,20,10],status,participants:standings.length,reset_at:'2026-12-20T05:00:00Z',
      attempt_match_id:status==='not_played'?null:'sample-attempt',
      result:status==='ranked'?result:null,streak:{current:3,best:6}}),
    dailySeedLeaderboard:async day=>{
      const finalized=day==='yesterday';
      return {date:finalized?'2026-12-18':date,
        game_id:'bundled-tictactoe',game_name:starter.name,finalized,
        entries:finalized?standings.slice(0,3).map((row,i)=>({...row,prize_tokens:[30,20,10][i]})):standings};
    },
    loadSavedContacts:async()=>{if(state==='people-failed')throw Error('Unavailable');},
    async messengerRequest(method,path,body){
      if(state==='calls-answered'&&path==='/users/peer?activity=true'){
        // Give the caller a newer outfit than the cached call history row.
        return {...person[0],picture_url:animals.butterfly,background:backgrounds[1].uri,online:true,blocked_by_you:false};
      }
      if(state.startsWith('profile-')){
        if(path==='/messenger/people')return [
          {...users[0],background:backgrounds[0].uri,name_effect:'effect-opal'},...users.slice(1),
        ];
        if(path==='/users/peer?activity=true'){
          if(state==='profile-unavailable')throw Error('Activity unavailable');
          const current={id:'peer',display_name:'Ada',online:true,blocked_by_you:false};
          return state==='profile-removed'?current:
            {...users[0],...current,picture_url:animals.butterfly,background:backgrounds[1].uri};
        }
      }
      if(path==='/messenger/people')return users;
      if(path.startsWith('/users?'))return state==='video'||state==='audio'
        ?person.map(row=>({...row,background:backgrounds[0].uri})):person;
      if(path.endsWith('/info'))return active;
      if(path==='/messenger/call-history')return {calls:body.calls.map(call=>{
        if(state==='calls-missed'&&call.room===room.id)return {outcome:'unanswered'};
        if(state==='calls-ongoing')return {outcome:'answered',connected:true};
        if(state==='calls')return {outcome:'unknown'};
        return {outcome:'answered',duration_ms:83000};
      })};
      if(path.startsWith('/v2/'))return {items:[{...starter,id:'bundled-tictactoe',version:1}],next_cursor:null};
      if(path.startsWith('/messenger/inbox'))return {items:state==='calls-empty'?[]:state.startsWith('calls')?calls:feed,older:null,
        // Inbox updates merge into the cached summaries. Explicitly clear
        // Ada's unread badge when leaving the unread inbox scenario.
        summaries:{rooms:{
          [room.id]:{room:room.id,muted:false,unread:state==='messages'?1:0,latest:directLatest.id,sender:directLatest.sender},
        }}};
      return {items:messages,older:null,room:active};
    },
    async request(method,path){
      if(method==='GET'&&path==='/me/legacy-clubs')return {available:false};
      if(path==='/users/me/safety-reports'){
        if(state==='safety-error')throw Error('Failed');
        return {};
      }
      if(path==='/me/feedback?limit=8'){
        if(state==='build-loading')return new Promise(()=>{});
        if(state==='build-error')throw Error('History unavailable');
        return {items:state==='build-empty'?[]:[summary],next_cursor:null};
      }
      if(path==='/me/feedback-approvals'){
        if(state==='approvals-error')throw Error('Approvals unavailable');
        return {items:state==='approvals-empty'?[]:[{...summary,proposal:'Highlight the last move on the board.',requested_at:at}]};
      }
      if(path==='/me/feedback/'+id)return {...summary,text:'Show the last move',attachments:[{name:'notes.txt',mime:'text/plain'}]};
      // Later polls must not append the same turn while CI waits for the OS.
      if(path.includes('/events?'))return {total:1,state:'closed',items:!path.endsWith('?after=0')?[]:[{id:'turn1',at,state:'closed',role:'agent',
        text:'Updated the board.',reproduced:true,analysis:'The last move now has a highlight.',links:[{id:'tictactoe',name:starter.name}]}]};
      if(path==='/me/avatar'){
        if(state==='avatars-error')throw Error('Could not load profile pictures.');
        return {catalog:Object.values(animals).slice(0,2).map((picture_url,i)=>({picture_url,owned:true,selected:i===0}))};
      }
      if(path==='/users/me/store/collections')return {verification_required:false,collections:SHOP_COLLECTIONS.map(({id,reward_tokens})=>({id,reward_tokens,claimed:false}))};
      if(path==='/me/record'){
        if(state==='shop-pass-loading')return new Promise(()=>{});
        if(state==='shop-pass-error'||state==='record-failed')throw Error('Record unavailable');
        if(state.startsWith('shop'))return {pass};
        return {...played,display_name:'Sam',user_id:'sample',win_rate:.5,matches_played:4,tokens_earned:18,
          played_games:[played],daily,badges,showcased_badges:['first-match'],pass:{claimed:1,total:badges.length,tiers:badges}};
      }
      if(path==='/me/pass')return pass;
      throw Error('Unmapped request '+path);
    },
  };
}
