// Test-only entry point. It never runs inside a distributed build.
import React,{useEffect,useState} from 'react';
import {Dimensions,Keyboard,Platform,ScrollView,View,StatusBar} from 'react-native';
import {GestureHandlerRootView} from 'react-native-gesture-handler';
import {SafeAreaProvider,SafeAreaView} from 'react-native-safe-area-context';
import {activate,activateMatchCheckboxes,buttonBusy,buttonReady,buttonSelected,delay,dismissReviewDialogs,nativeInput,registered,waitForDialogs} from './controls';
import {colors} from './src/ui/components';
import {CHAT_SPLIT_WIDTH} from './src/ui/ChatViewport';
import {createCases} from './pairedCases';
import {Extra} from './extra';
import groups from './cases.json';
import animals from './animals.json';
import backgrounds from './visual-backgrounds.json';
import {REACTION_EMOTES} from './src/core/reactions';

const keys=Object.values(groups).flatMap(section=>Object.keys(section));
const timedInvite=keys.indexOf('platform-edge-stakes+Invite your friends to play+Match options+5 ✦+3 min');
const inviteReady={label:'Ready window in seconds',edited:'3001'};
const inviteBank={label:'Time bank per player in seconds',edited:'6001'};
const inviteKeyboardFields=new Map([
  ['invite-keyboard-ready',inviteReady],
  ['invite-keyboard-bank',inviteBank],
]);
const special=['guest','loading','error','offline','ready','claimed','boundary','graphics','boards','invalid','visitors','ranked','unranked'];
let renderError='';
class Catch extends React.Component{
  state={failed:false};
  static getDerivedStateFromError(){return {failed:true};}
  componentDidCatch(error){renderError=String(error)+' '+String(error.stack).slice(0,300);}
  render(){return this.state.failed?null:this.props.children;}
}
async function waitForLayout(ready,description){
  for(let tries=0;tries<80;tries++){
    if(renderError)throw Error(renderError);
    if(ready())return;
    await delay(100);
  }
  throw Error('Missing '+description+' layout');
}
function rewardViewport(){
  const ref=React.createRef<ScrollView>();
  let content=0,viewport=0,offset=0;
  const props: React.ComponentPropsWithRef<typeof ScrollView>={ref};
  if(Platform.OS==='android'){
    props.onLayout=({nativeEvent})=>{viewport=nativeEvent.layout.height;};
    props.onContentSizeChange=(_,height)=>{content=height;};
    props.onScroll=({nativeEvent})=>{offset=nativeEvent.contentOffset.y;};
    props.scrollEventThrottle=16;
  }
  return {ref,props,async reveal(){
    if(Platform.OS!=='android'){
      ref.current!.scrollToEnd({animated:false});
      return;
    }
    // Child layout can fire before Android commits the expanded ScrollView.
    // The shorter missions panel can fit entirely on a tablet. Confirm the
    // native offset at the measured bottom, including a zero scroll range.
    await waitForLayout(()=>viewport>0&&content>0,'reward panel dimensions');
    await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));
    const bottom=()=>Math.max(0,content-viewport);
    ref.current!.scrollTo({y:bottom(),animated:false});
    await waitForLayout(()=>Math.abs(bottom()-offset)<=1,'bottom of reward panel');
  }};
}
async function focusInviteClock(label){
  const scroll=globalThis.reviewInviteScroll?.current;
  const input=nativeInput(label);
  const bank=label===inviteBank.label;
  if(!scroll||!input)throw Error('Missing invite clock input or scroll view');
  if(bank){
    scroll.scrollToEnd({animated:false});
    await delay(250);
  }
  input.focus();
  await waitForLayout(()=>input.isFocused()&&Boolean(Keyboard.metrics()?.height),
    'focused clock input and software keyboard');
  await delay(350);
  if(bank||Platform.OS==='ios'){
    // The keyboard shrinks the dialog body above its pinned footer. On iOS
    // the initial programmatic Ready focus can leave its value below that
    // viewport, even though UIKit reports the input as focused.
    scroll.scrollToEnd({animated:false});
    await delay(250);
  }
  const keyboard=Keyboard.metrics();
  if(!input.isFocused()||!keyboard?.height)throw Error('Clock field lost focus or the software keyboard closed');
  return keyboard;
}
async function connect(show){
  if(Platform.OS==='web'){
    globalThis.pairedShow=show;
    return;
  }
  const {File,Paths}=require('expo-file-system');
  const input=new File(Paths.document,'request.txt');
  const output=new File(Paths.document,'result.json');
  let last='';
  const {width,height}=Dimensions.get('window');
  output.write(JSON.stringify({ready:true,width,height}));
  while(true){
    await delay(90);
    const ticket=input.exists?input.textSync():'';
    if(ticket===last)continue;
    if(ticket===last+'-edited'&&inviteKeyboardFields.has(last)){
      const {label,edited}=inviteKeyboardFields.get(last);
      last=ticket;
      let failure='';
      try{
        await waitForLayout(()=>registered(label,edited)&&nativeInput(label)?.isFocused()&&
          Boolean(Keyboard.metrics()?.height),'edited clock value with the software keyboard open');
        if(ticket==='invite-keyboard-bank-edited'&&!registered(inviteReady.label,inviteReady.edited)){
          throw Error('Ready window edit was lost when switching clock fields');
        }
      }catch(error){failure=String(error);}
      output.write(JSON.stringify({ticket,failure,value:failure?null:edited,keyboard:Keyboard.metrics()}));
      continue;
    }
    if(Platform.OS==='android'&&ticket==='invite-keyboard-bank'){
      // Keep the same modal window and IME session while changing fields.
      const editingReady=last==='invite-keyboard-ready-edited'&&registered(inviteReady.label,inviteReady.edited)&&
        nativeInput(inviteReady.label)?.isFocused()&&Keyboard.isVisible();
      last=ticket;
      let failure='',keyboard;
      try{
        if(!editingReady)throw Error('Ready window must be edited with the keyboard open before switching fields');
        keyboard=await focusInviteClock(inviteBank.label);
      }catch(error){failure=String(error);}
      output.write(JSON.stringify({ticket,failure,width,height,keyboard}));
      continue;
    }
    if(ticket==='invite-keyboard-submit'&&last==='invite-keyboard-bank-edited'){
      last=ticket;
      let failure='',keyboard;
      try{
        await waitForLayout(()=>globalThis.reviewNotice==='Not enough tokens to create a match.'&&
          buttonReady('Create invite')&&buttonSelected('5 ✦')&&buttonSelected('3 min')&&buttonSelected('None')&&
          registered(inviteReady.label,inviteReady.edited)&&registered(inviteBank.label,inviteBank.edited),
          'insufficient tokens notice with the edited clocks, original options and enabled invite action');
        keyboard=Keyboard.metrics();
        if(!keyboard?.height)throw Error('Software keyboard closed after Create invite');
      }catch(error){failure=String(error);}
      output.write(JSON.stringify({ticket,failure,notice:globalThis.reviewNotice,keyboard}));
      continue;
    }
    const field=inviteKeyboardFields.get(ticket)?.label;
    if(!/^\d+$/.test(ticket)&&!field)continue;
    last=ticket;
    const result=await show(field?timedInvite:Number(ticket),field);
    output.write(JSON.stringify({ticket,...result}));
  }
}
export default function Paired(){
  const [screen,setScreen]=useState(null);
  useEffect(()=>{
    // A fresh key forces a layout event even when two cases have equal bounds.
    // Never accept a late callback for a previous case as readiness for this one.
    function present(key,children){
      return new Promise((resolve,reject)=>{
        // A simulator can also be cold after a mid-inventory app restart.
        // onLayout still resumes immediately on a healthy device.
        const timeout=Platform.OS==='ios'?20000:8000;
        const timer=setTimeout(()=>reject(Error('No layout for '+key)),timeout);
        setScreen(<View key={key} style={{flex:1}} onLayout={({nativeEvent:{layout}})=>{
          if(layout.width>0&&layout.height>0){
            clearTimeout(timer);
            resolve();
          }
        }}>{children}</View>);
      });
    }
    connect(async (index,keyboardField)=>{
      const key=keys[index];
      let failure='',keyboard;
      let walkthroughStep=0;
      renderError='';
      try{
        const [state,...commands]=key.split('+');
        if(Platform.OS==='ios')await dismissReviewDialogs();
        await present('reset-'+index,null);
        const inviteScroll=keyboardField?{current:null}:undefined;
        globalThis.reviewInviteScroll=inviteScroll;
        // Selection can leave a free match. Staked matches use the
        // individual Leave action and must always preview the payout.
        const fixture=state==='platform-saved-leave'&&commands.includes('Select')?'platform-saved-free':state;
        const expectedInviteClock=keyboardField?{
          ready_seconds:Number(inviteReady.edited),bank_seconds:Number(inviteBank.edited),
          turn_seconds:180,increment_seconds:0,delay_seconds:0,
        }:null;
        const Page=special.includes(state)||state.startsWith('platform-')||state.startsWith('seed-')?
          createCases(fixture,expectedInviteClock):Extra;
        // Bind each callback to its own capture so a late event cannot
        // satisfy the next screen's readiness check.
        const avatars=new Set();
        globalThis.reviewAvatar=(url,onLoaded)=>()=>{
          onLoaded?.();
          avatars.add(url);
        };
        let dailyChallengeLayout=false;
        globalThis.reviewDailyChallenge=({nativeEvent:{layout}})=>{
          dailyChallengeLayout=layout.width>0&&layout.height>0;
        };
        const recipientGroups=new Set();
        globalThis.reviewRecipientGroup=label=>({nativeEvent:{layout}})=>{
          if(layout.width>0&&layout.height>0)recipientGroups.add(label);
        };
        const equippedItems=new Set(), storeArtwork=new Set();
        globalThis.reviewEquippedItem=id=>({nativeEvent:{layout}})=>{
          if(layout.width>0&&layout.height>0)equippedItems.add(id);
        };
        globalThis.reviewStoreArtwork=label=>()=>storeArtwork.add(label);
        const storeSamples=new Set<string>();
        globalThis.reviewStoreSample=Platform.OS==='ios'&&key==='shop+Names'?
          id=>({nativeEvent:{layout}})=>{
            if(layout.width>0&&layout.height>0)storeSamples.add(id);
          }:undefined;
        let countrySearch=false;
        globalThis.reviewCountrySearch=({nativeEvent:{layout}})=>{
          countrySearch=layout.width>0&&layout.height>0;
        };
        const rating=new Set();
        globalThis.reviewRating=Object.fromEntries(['summary','prompt','thanks'].map(stage=>[
          stage,({nativeEvent:{layout}})=>{if(layout.width>0&&layout.height>0)rating.add(stage);},
        ]));
        const badges=new Set();
        globalThis.reviewBadge=id=>({nativeEvent:{layout}})=>{
          if(layout.width>0&&layout.height>0)badges.add(id);
        };
        const ranks={'friends-tokens':[],'global-tokens':[],'global-wins':[]};
        globalThis.reviewRank=(scope,index,id)=>({nativeEvent:{layout}})=>{
          if(ranks[scope]&&layout.height>0)ranks[scope][index]=id;
        };
        const emptyBoards=new Set();
        globalThis.reviewEmptyBoard=scope=>({nativeEvent:{layout}})=>{
          if(layout.width>0&&layout.height>0)emptyBoards.add(scope);
        };
        let claimed=false;
        globalThis.reviewClaimed=({nativeEvent:{layout}})=>{claimed=layout.height>0;};
        const chartSizes=new Set();
        globalThis.reviewChart=count=>({nativeEvent:{layout}})=>{
          if(layout.width>0&&layout.height>0)chartSizes.add(count);
        };
        let standings='';
        globalThis.reviewStandings=date=>({nativeEvent:{layout}})=>{
          if(layout.width>0&&layout.height>0)standings=date;
        };
        let history=null;
        globalThis.visualRecordPending=false;
        globalThis.reviewRecord=node=>{history=node;};
        let roster=false, callControls=false;
        globalThis.reviewRoster=({nativeEvent:{layout}})=>{roster=layout.height>0;};
        globalThis.reviewCamera=true;
        globalThis.reviewConnected=(state==='audio'||state==='video')&&commands.length>0;
        globalThis.reviewPainted=null;
        globalThis.reviewIdentity=null;
        globalThis.reviewCallControls=height=>{callControls=height>8;};
        globalThis.reviewThread=false;
        let peerReady=false;
        // The history row, details and profile load independently. The
        // avatar in the row cannot signal readiness for either later view.
        const stackedAvatars=new Set();
        // The avatar and backdrop load independently. The recipient list
        // can already have painted the old backdrop behind the dialog.
        const profileImages=new Map();
        const backdrops=new Set<string>();
        globalThis.reviewBackdrop=picture=>()=>{backdrops.add(picture);};
        const refreshedProfileReady=()=>{
          const profile=profileImages.get('72:effect-sunset');
          return profile?.picture_url===animals.butterfly&&profile.background===backgrounds[1].uri&&
            backdrops.has(profile.background);
        };
        globalThis.reviewProfile=(id,profile,stacked,size)=>()=>{
          if(profile?.id==='peer'&&profile?.background&&profile?.frame==='frame-tide'){
            profileImages.set(size+':'+profile.name_effect,profile);
          }
          if(profile?.frame!=='frame-tide'||profile?.name_effect!=='effect-sunset')return;
          if(id==='peer')peerReady=true;
          if(stacked&&profile.id==='peer')stackedAvatars.add(size);
        };
        const previews=new Map<string,string>();
        let latestMessage:{text:string;id:string}|undefined;
        globalThis.reviewPreview=(text,id)=>({nativeEvent:{layout}})=>{
          if(layout.width>0&&layout.height>0)previews.set(text,id);
        };
        globalThis.reviewLatest=(text,id)=>({nativeEvent:{layout}})=>{
          if(layout.width>0&&layout.height>0)latestMessage={text,id};
        };
        globalThis.reviewReactions=new Set();
        globalThis.reviewNotice=null;
        globalThis.reviewDialog=null;
        let accountCardY:number|undefined;
        globalThis.reviewAccountCard=({nativeEvent:{layout}})=>{
          if(layout.height>0)accountCardY=layout.y;
        };
        globalThis.reviewPageLoaded=null;
        let payoutReady=false,remaining='';
        const drawerRows=new Set<string>();
        globalThis.reviewDrawerRow=kind=>({nativeEvent:{layout}})=>{
          if(layout.width>0&&layout.height>0)drawerRows.add(kind);
        };
        globalThis.reviewPayout=({nativeEvent:{layout}})=>{payoutReady=layout.width>0&&layout.height>0;};
        globalThis.reviewClock=value=>{remaining=value;};
        let tour=null;
        globalThis.reviewWalkthrough=value=>{tour=value;};
        if(state==='platform-edge-inbox')globalThis.visualNotificationsPending=false;
        const rewardScroll=state==='ready'||state==='claimed'?rewardViewport():undefined;
        await present(key,<Catch><Page state={state} rewardScroll={rewardScroll?.props}/></Catch>);
        // Let effects register controls before the first command. Keep all
        // per-screen readiness checks and the final compositor settle below.
        if(commands.length||key==='signin'||key==='platform-edge-region')await delay(100);
        if(key==='platform-saved-payout'||key==='platform-saved-timer'){
          const payout=key==='platform-saved-payout';
          await waitForLayout(()=>registered(payout?'Leave match':'Resign')&&
            (payout?payoutReady:remaining==='3:00'),payout?'match payout':'remaining turn time');
        }
        // Email now opens in a separate step, including the empty email capture.
        if(state==='signin'&&(!commands.length||commands[0].startsWith('Email='))){
          await activate('Email');
          await waitForLayout(()=>registered('Email',''),'email login form');
        }
        if(state==='contacts-busy'){
          await waitForDialogs();
          const action='Import all (5)';
          // Let the modal finish moving focus before the upload removes Close.
          await waitForLayout(()=>buttonReady(action)&&buttonReady('Cancel')&&buttonReady('Close dialog')&&
            (Platform.OS!=='web'||document.activeElement?.getAttribute('aria-label')==='Close dialog'),
            'contact chooser before import');
          await Promise.race([
            activate(action).then(()=>{throw Error('Contact import finished before capture');}),
            waitForLayout(()=>buttonBusy(action)&&buttonReady('Cancel',true)&&buttonReady('Clear selection',true)&&
              !registered('Close dialog')&&[0,1,2,3,4].every(i=>buttonReady('contact-'+i,true)),
              'pending contact import with locked selection'),
          ]);
        }
        if(state==='platform-edge-inbox'){
          await waitForDialogs();
          await waitForLayout(()=>globalThis.visualNotificationsPending&&buttonBusy('Load more notifications'),
            'pending notification page with disabled load action');
        }
        const accountChoicesReady=()=>buttonReady('Merge accounts permanently')&&
          buttonReady('Stay on current account')&&buttonReady('Sign out and switch accounts');
        if(state==='platform-edge-switch'){
          await waitForDialogs();
          await waitForLayout(accountChoicesReady,'merge, stay and switch actions');
        }
        const unlinkEmail='Unlink Email · sam@example.test';
        if(state==='platform-edge-unlink'){
          await waitForLayout(()=>buttonReady('account-logins-toggle')&&!registered(unlinkEmail)&&
            !registered('Link a verified login'),'collapsed linked logins');
          await activate('account-logins-toggle');
          await waitForLayout(()=>buttonReady(unlinkEmail)&&buttonReady('Link a verified login'),'expanded linked logins');
        }
        if(state==='platform-edge-edit'||state==='platform-edge-edit-offline'||state==='platform-edge-edit-disconnect'){
          await waitForLayout(()=>buttonReady('account-logins-toggle')&&buttonReady('Edit profile')&&
            buttonReady('Request account deletion',state==='platform-edge-edit-offline')&&
            !registered('Display name')&&!registered('Link a verified login'),'closed profile editor and account actions');
        }
        if(state==='platform-edge-region'||key==='signin+Phone number'){
          await activate('More options');
          await waitForLayout(()=>buttonReady('Phone number'),'phone login option');
        }
        if(state==='platform-edge-region'){
          await activate('Phone number');
          await waitForLayout(()=>buttonReady('Choose phone country or region'),'phone login form');
        }
        if(state==='guest')await waitForLayout(()=>buttonReady('Log in'),'guest daily panel');
        if(key==='menu'||key==='trusted'){
          await waitForLayout(()=>['streak','leaderboard','record'].every(id=>drawerRows.has(id)),
            'separate Challenges, Leaderboard and Achievements rows');
        }
        if(key==='trusted'&&Platform.OS==='ios'){
          await waitForLayout(()=>drawerRows.has('approvals')&&drawerRows.has('analytics'),
            'trusted drawer actions');
          await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));
        }
        if(state==='platform-edge-streak'||state==='platform-edge-counted'){
          await waitForLayout(()=>!registered('Close dialog')&&buttonReady('daily-buy-freeze')&&
            (state==='platform-edge-streak'?buttonReady('daily-mission-play-moves'):!registered('daily-mission-play-moves')),
            'inline mission controls');
        }
        if(rewardScroll){
          // Inline missions can push both milestone states below the fold.
          // Wait for the final challenge row to lay out before scrolling.
          await waitForLayout(()=>rewardScroll.ref.current&&dailyChallengeLayout&&buttonReady('daily-seed-play')&&buttonReady('Leaderboard')&&
            buttonReady('daily-mission-play-moves')&&(state==='ready'?buttonReady('Claim'):!registered('Claim'))&&
            claimed===(state==='claimed'),'daily missions, milestone and challenge controls');
          await rewardScroll.reveal();
        }
        if(state==='error')await waitForLayout(()=>buttonReady('Try again'),'unavailable challenge');
        if(state==='build-error')await waitForLayout(
          ()=>globalThis.reviewNotice==='History unavailable'&&buttonReady('Try again'),
          'Build history error and enabled retry');
        if(state==='platform-edge-analytics')await waitForLayout(
          ()=>chartSizes.has(1)&&registered('Zoom in'),'populated analytics graph');
        if(state==='platform-edge-analytics-error')await waitForLayout(
          ()=>globalThis.reviewNotice==='Could not load analytics.'&&registered('Try again'),'analytics failure and retry');
        if(state==='platform-edge-download'||state==='platform-edge-stakes'){
          // The player count used to be static text. Require both shortcuts
          // to have their own enabled handler before opening any dialogs.
          await waitForLayout(()=>buttonReady('2 players · Pass and play',false,'game-detail-pass')&&
            buttonReady('Single player · Play against the computer',false,'game-detail-solo-computer')&&
            buttonReady('Play against the computer')&&buttonReady('game-detail-rules')&&
            buttonReady('game-detail-walkthrough')&&buttonReady('game-detail-tutorial'),
            'game details shortcuts, Computer action, rules, walkthrough and tutorial');
        }
        if(state==='platform-edge-visitor')await waitForLayout(
          ()=>buttonReady('Log in')&&emptyBoards.has('global'),'guest achievements and empty token standings');
        if(state==='record'){
          await waitForLayout(()=>buttonReady('achievement-play')&&['first-match','first-win','five-wins'].every(id=>
            badges.has(id)&&buttonReady('pass-tier-'+id)),'achievement Play and earned, claimable and locked badges');
        }
        if(state==='record-failed')await waitForLayout(
          ()=>globalThis.reviewNotice==='Record unavailable'&&buttonReady('Try again'),'record error and retry');
        if(state==='platform-saved-record'){
          await waitForLayout(()=>history&&globalThis.visualRecordPending&&registered('Load more matches'),
            'pending finished match page and Load more action');
        }
        if(state==='platform-chat-roster'){
          await waitForLayout(()=>roster&&!registered('New chat'),'participant loading message');
        }
        if(state==='audio'||state==='video'){
          await waitForLayout(()=>callControls&&registered('End call'),'call controls');
        }
        if(state==='platform-edge-random'){
          await waitForLayout(()=>registered('Play against the computer'),'random opponent waiting card');
        }
        if(state==='platform-edge-stakes'){
          await waitForLayout(()=>rating.has('summary'),'game rating summary');
        }
        if(state==='platform-edge-rating'){
          await waitForLayout(()=>rating.has('prompt')&&registered('game-vote-up')&&
            registered('game-vote-down'),'postgame rating prompt');
        }
        if(state==='platform-guest-matches'){
          await waitForLayout(()=>registered('Log in to see your matches'),'guest match list');
        }
        if(['platform-chat-games','platform-chat-draft','thread','group'].includes(state)){
          // A cached transcript can lay out before the room response
          // enables communication for these fixtures.
          await waitForLayout(()=>globalThis.reviewThread&&registered('Send')&&
            registered('Audio call')&&registered('Video call'),'conversation and communication controls');
        }
        if(state==='thread'||state==='group'){
          // The scroll view can lay out with older history. On split screens
          // also require the matching room, sender and message in the inbox.
          const text=state==='group'?'Who wants to play?':'Good morning';
          const preview=state==='group'?'Bea: '+text:text;
          const split=Dimensions.get('window').width>=CHAT_SPLIT_WIDTH;
          await waitForLayout(()=>latestMessage?.text===text&&(!split||previews.get(preview)===latestMessage.id),
            'latest '+state+' message and matching inbox preview');
        }
        if(state==='platform-chat-games')await waitForLayout(
          ()=>globalThis.reviewNotice==='Game suggestions unavailable','game picker error');
        if(state==='platform-chat-calls-error')await waitForLayout(
          ()=>globalThis.reviewNotice==='Call history unavailable','call history error');
        if(state==='platform-saved-welcome'||state==='catalog'){
          await waitForLayout(()=>registered('Tic-tac-toe'),'visible catalog card');
        }
        if(state==='catalog'||state.startsWith('today-')){
          await waitForLayout(()=>dailyChallengeLayout&&buttonReady('daily-seed-play')&&
            registered('Share result')===(state==='today-ranked'),'daily challenge and result');
        }
        if(state.startsWith('calls')&&state!=='calls-empty')await waitForLayout(
          ()=>peerReady&&registered('Call info for Ada'),'equipped caller in history');
        if(state==='messages'||state.startsWith('profile-'))await waitForLayout(
          ()=>peerReady&&previews.has('Good morning')&&previews.has('Bea: Who wants to play?'),'both previews and the equipped profile');
        if(state==='platform-picker')await waitForLayout(
          ()=>REACTION_EMOTES.every(emote=>buttonReady('reaction-pick-'+emote)),'enabled reaction picker');
        if(state==='platform-reactions')await waitForLayout(
          ()=>globalThis.reviewReactions.size===3,'all three reaction chips');
        if(state.startsWith('leaders')){
          const boardReady=scope=>{
            if(state==='leaders-empty')return emptyBoards.has(scope);
            if(state==='leaders-error')return globalThis.reviewNotice==='Rankings unavailable'&&buttonReady('Try again');
            return ranks[scope+'-tokens'].join(',')===(scope==='friends'?'0,sample,3':'0,sample,2,3,4');
          };
          await waitForLayout(()=>boardReady('friends')&&buttonReady('Leaderboard: Global'),'friends standings '+state);
          globalThis.reviewNotice=null;
          ranks['friends-tokens']=[];
          await activate('Global');
          await waitForLayout(()=>boardReady('global')&&buttonReady('Leaderboard: Wins'),'global standings '+state);
        }
        // Both the long Next/Back keys and the compact step keys drive the
        // same fixture. The forward control keeps its ID while alternating
        // between explaining the next move and playing it.
        async function waitForStep(step){
          await waitForLayout(()=>{
            if(tour?.step!==step||tour.move!==Math.floor((step-1)/2))return false;
            if(step===15)return tour.finished&&buttonReady('walkthrough-replay')&&
              buttonReady('walkthrough-exit-end')&&buttonReady('walkthrough-begin-play');
            // The history remote also has a rewind, scoped to the current sequence.
            if(step>1&&!buttonReady('Replay walkthrough',false,'walkthrough-start'))return false;
            const forward=step%2===0?'Show move':'Next →';
            if(!buttonReady(forward,false,'walkthrough-next'))return false;
            if(step===1)return buttonReady('walkthrough-back',true);
            if(step%2===0)return buttonReady('walkthrough-back');
            return buttonReady('walkthrough-skip-explanation')&&
              [0.5,1,2].every(speed=>buttonReady('walkthrough-speed-'+speed));
          },'walkthrough position and controls at step '+step);
          walkthroughStep=step;
        }
        if(state==='tutorial')await waitForStep(1);
        async function checkPicturePicker(opener:string){
          const portrait='account-avatar-button';
          const pictures=[animals.ant,animals.bat];
          const choices=pictures.map(url=>'avatar-choice-'+url);
          const closed=()=>buttonReady(opener)&&buttonReady(portrait)&&choices.every(choice=>!registered(choice));
          await waitForDialogs();
          await waitForLayout(closed,'collapsed profile picture picker');
          await activate(opener);
          await waitForLayout(()=>pictures.every(url=>avatars.has(url))&&choices.every(choice=>buttonReady(choice)),
            'both decoded account pictures and enabled choices');
          await activate(portrait);
          await waitForLayout(closed,'closed profile picture picker');
        }
        if(key==='platform-edge-edit')await checkPicturePicker('account-avatar-button');
        if(state.startsWith('shop')&&commands[0]==='More'){
          // The menu can register while the Store underneath it still shows
          // Loading. Wait for the wallet and first cards before opening it.
          await waitForLayout(()=>buttonReady('Manage equipped items')&&buttonReady('Preview: Ant'),
            'loaded Store behind More');
        }
        for(const command of commands){
          if(state==='tutorial'&&command.startsWith('step=')){
            const target=Number(command.slice(5));
            if(!Number.isInteger(target)||target<walkthroughStep||target>15)throw Error('Invalid walkthrough target '+command);
            while(walkthroughStep<target){
              await activate('walkthrough-next');
              await waitForStep(walkthroughStep+1);
            }
            continue;
          }
          const individualMatchCount=command==='Select all'&&['platform-saved-bulk','platform-saved-two','platform-saved-leave'].includes(state)
            ?state==='platform-saved-two'?2:1
            :0;
          const selectRecipient=command==='Select'&&(state==='messages'||state==='calls');
          // Keep the existing capture keys for the individual-selection cases.
          if(individualMatchCount)await activateMatchCheckboxes(individualMatchCount);
          else if(selectRecipient)await activate('recipient-bea');
          else if(state==='platform-edge-unlink'&&command==='Unlink *')await activate(unlinkEmail);
          else await activate(state==='signin'&&command==='Guest'?'Play as guest':command);
          if(command==='Sign out and switch accounts'){
            await waitForLayout(()=>globalThis.reviewNotice==='Could not switch accounts.'&&accountChoicesReady(),
              'account switch error and enabled choices');
          }
          if(state==='platform-edge-edit'&&(command==='Edit profile'||command==='Display name=Samantha')){
            const draft=command==='Edit profile'?'Sam':'Samantha';
            const editorReady=()=>registered('Display name',draft)&&buttonReady('Save')&&
              buttonReady('Profile picture',false,'account-avatar-button')&&buttonReady('Change profile picture');
            await waitForLayout(editorReady,'editable profile with picture controls and display name '+draft);
            if(command==='Display name=Samantha'&&key.endsWith('+'+command)){
              await checkPicturePicker('Change profile picture');
              await waitForLayout(editorReady,'unchanged profile draft after closing the picture picker');
            }
          }
          if(command==='Choose phone country or region'){
            // The closed form can still be on screen after the press resolves.
            await waitForLayout(()=>countrySearch&&registered('Search countries or regions','')&&
              buttonReady('Afghanistan (+93)')&&buttonReady('Aruba (+297)')&&buttonReady('Show more'),
              'country search, initial choices and more results');
          }
          if(command==='Search countries or regions=Canada'||command==='Search countries or regions=No such place'){
            const term=command.split('=')[1];
            await waitForLayout(()=>registered('Search countries or regions',term)&&!registered('Show more')&&
              !registered('Aruba (+297)')&&(term==='Canada'?buttonReady('Canada (+1)'):!registered('Canada (+1)')),
              'filtered country choices');
          }
          if(command==='walkthrough-next')await waitForStep(walkthroughStep+1);
          if(command==='walkthrough-back')await waitForStep(walkthroughStep-1);
          if(command==='walkthrough-replay')await waitForStep(1);
          if(command.startsWith('walkthrough-speed-'))await waitForLayout(()=>
            tour?.speed===Number(command.slice('walkthrough-speed-'.length)),'chosen walkthrough speed');
          if(command==='walkthrough-skip-explanation')await waitForStep(4);
          await delay(220);
          if(state==='platform-edge-stakes'&&command==='Invite your friends to play'){
            await waitForLayout(()=>buttonReady('Match options')&&buttonReady('Create invite'),'invite setup');
            await waitForDialogs();
          }
          if(command==='Match options'){
            await waitForLayout(()=>buttonReady('5 ✦')&&buttonReady('3 min')&&buttonSelected('No clock'),
              'entry and clock choices');
          }
          if(state==='platform-edge-stakes'&&command==='5 ✦'){
            await waitForLayout(()=>buttonSelected('5 ✦')&&buttonSelected('No clock')&&buttonReady('Create invite'),
              'five-token invite without a clock');
          }
          if(state==='platform-edge-stakes'&&command==='3 min'){
            await waitForLayout(()=>buttonSelected('5 ✦')&&buttonSelected('3 min')&&!buttonSelected('No clock')&&
              registered(inviteReady.label,'300')&&registered(inviteBank.label,'600')&&buttonReady('Create invite'),
              'three-minute invite with the starting ready window and time bank');
          }
          if(command==='Create invite'){
            await waitForLayout(()=>globalThis.reviewNotice==='Not enough tokens to create a match.'&&
              buttonSelected('5 ✦')&&buttonSelected('No clock')&&buttonReady('Create invite'),
              'insufficient tokens notice with the original options and enabled invite action');
          }
          if(state==='platform-edge-analytics'&&command==='Break down by*'){
            // UIKit can present the menu after its choices have registered.
            // Selecting Country before presentation can strand the old sheet.
            await waitForLayout(()=>registered('Country')&&registered('Close dialog'),'breakdown choices');
            await waitForDialogs();
          }
          if(state==='platform-edge-analytics'&&command==='Country'){
            // The label can change while the original single line is still
            // mounted. Require the fixture's eleven-country response to lay out.
            await waitForLayout(()=>chartSizes.has(11)&&registered('Break down by · Country')&&!registered('Close dialog'),
              'country graph with the menu closed');
            if(Platform.OS==='ios')await delay(380);
          }
          if(state==='leaders'&&command==='Wins')await waitForLayout(
            ()=>ranks['global-wins'].join(',')==='0,sample,2,3,4','global wins');
          if(state==='leaders'&&command==='Friends')await waitForLayout(
            ()=>ranks['friends-tokens'].join(',')==='0,sample,3','filtered friends in ranking order');
          if(state.startsWith('shop')&&commands[0]==='More'){
            // UIKit may expose the choices before presenting the dialog.
            // Tapping during presentation can strand the menu over the form.
            if(command==='More'){
              await waitForLayout(()=>registered('Saved looks')&&registered('Close dialog'),'store menu choices');
              await waitForDialogs();
            }else{
              await waitForLayout(()=>!registered('Close dialog')&&!registered('Saved looks')&&
                (command!=='Saved looks'||registered('Look name'))&&
                (command!=='Owned'||registered('Back to shop')),'store section '+command);
              if(Platform.OS==='ios')await delay(380);
            }
          }
          if(state==='shop'&&command==='Preview: Ant'){
            // Wide web previews inline. Other layouts open the review
            // automatically. Close it before checking the selected outfit,
            // then explicitly open it at the next checkpoint on every device.
            if(Platform.OS!=='web'||Dimensions.get('window').width<1000){
              await waitForLayout(()=>registered('store-apply-look')&&registered('Close dialog'),'automatic look review');
              await waitForDialogs();
              await activate('Close dialog');
              if(Platform.OS==='ios')await delay(380);
            }
            await waitForLayout(()=>registered('Review look')&&!registered('store-apply-look'),'inline outfit preview');
          }
          if(command==='Unlink *'||command==='Unlink login'){
            const failed=command==='Unlink login';
            await waitForLayout(()=>buttonReady('Link a verified login')&&buttonReady('Unlink login')&&
              buttonReady('Cancel')&&(!failed||globalThis.reviewNotice==='Could not unlink this login.'),
              failed?'unlink error and available actions':'unlink confirmation');
          }
          if(command==='Review look'){
            await waitForLayout(()=>registered('store-apply-look')&&registered('Close dialog'),'outfit review controls');
          }
          if(state==='today-ranked'&&['Leaderboard','Yesterday'].includes(command)){
            const date=command==='Yesterday'?'2026-12-18':'2026-12-19';
            await waitForLayout(()=>standings===date,'daily standings for '+date);
          }
          if(state==='platform-saved-record'&&command==='Load more matches'){
            await waitForLayout(()=>registered('Open match')&&registered('Play again')&&
              !registered('Load more matches'),'older result and match controls');
            history.scrollToEnd({animated:false});
          }
          if(command==='Call info for Ada'){
            await waitForLayout(()=>registered('Profile')&&registered('Message')&&
              registered('Audio')&&registered('Video')&&stackedAvatars.has(96),'call details and equipped caller');
          }
          if(command==='Profile'&&state==='calls-answered'){
            await waitForLayout(()=>stackedAvatars.has(72)&&refreshedProfileReady()&&
              buttonReady('Block')&&buttonReady('Close dialog'),'refreshed caller profile and actions');
          }
          if((state==='thread'&&command==='Ada')||(state==='group'&&command==='Weekend players')){
            await waitForLayout(()=>buttonReady('Close dialog')&&buttonReady('Play')&&buttonReady('Mute chat')&&
              buttonReady('Report abuse')&&buttonReady('Block')&&
              (state==='thread'?!registered('Group name'):
                registered('Group name','Weekend players')&&buttonReady('Save group name',true)),
              'conversation options and participant actions');
            await waitForDialogs();
          }
          if(state==='group'&&command==='Group name=Team'){
            await waitForLayout(()=>registered('Group name','Team')&&buttonReady('Save group name'),
              'edited group name and enabled Save');
          }
          if(state==='group'&&command==='Play'){
            // The transcript stays visible while the debounced suggestions load.
            await waitForLayout(()=>!registered('Close dialog')&&registered('Find a game','')&&
              buttonReady('Done')&&buttonReady('Tic-tac-toe'),'populated group game picker');
          }
          if(command==='New chat'){
            await waitForLayout(()=>registered('Inbox')&&registered('Delete imported contacts')&&
              !registered('New chat')&&!registered('Open conversation'),'unselected recipient picker');
          }
          if(state.startsWith('profile-')&&command==='New chat'){
            await waitForLayout(()=>registered('Ada')&&profileImages.has('32:effect-opal'),'equipped recipient');
          }
          if(state.startsWith('profile-')&&command==='Ada'){
            await waitForLayout(()=>buttonReady('Close dialog')&&(state==='profile-unavailable'
              ?globalThis.reviewNotice==='Activity unavailable'&&profileImages.has('72:effect-opal')&&!registered('Block')
              :buttonReady('Block')&&(state==='profile-removed'||refreshedProfileReady())),
              'recipient profile and activity result');
          }
          if(command==='game-vote-up'){
            await waitForLayout(()=>rating.has('thanks')&&!registered('game-vote-up'),'rating confirmation');
          }
          if(command==='game-vote-down'){
            await waitForLayout(()=>registered('What could be better?','')&&
              registered('Skip')&&!registered('game-vote-down'),'vote feedback form');
          }
          if(command.startsWith('What could be better?=')){
            await waitForLayout(()=>registered('What could be better?',command.split('=')[1]),'game feedback text');
          }
          if(state.startsWith('build')&&command.includes('=')){
            const [field,draft]=command.split('=');
            await waitForLayout(()=>registered(field,draft),'Build draft');
          }
          if(individualMatchCount){
            await waitForLayout(()=>registered(`Delete selected (${individualMatchCount})`)&&
              !registered('Delete selected (0)'),'selected match count');
          }
          if(state==='platform-saved-bulk'&&command==='Delete selected (1)'){
            await waitForLayout(()=>buttonReady('Delete 1 match'),'saved match deletion confirmation');
            await waitForDialogs();
          }
          if(state==='platform-saved-bulk'&&command==='Delete 1 match'){
            await waitForLayout(()=>globalThis.reviewNotice==='Deleted 1 match.'&&
              !registered('Delete 1 match')&&buttonReady('Games'),'deleted saved match and empty list');
          }
          if(state==='platform-saved-leave'&&command==='Delete selected (1)'){
            await waitForLayout(()=>registered('Confirm leaving')&&registered('Close dialog'),'leave confirmation');
          }
          if(command==='New chat'||command==='New call'){
            await waitForLayout(()=>buttonReady('Select',false,'recipient-peer')&&buttonReady('Select',false,'recipient-bea')&&
              buttonReady('Unblock')&&!registered('Remove'),'unselected Ada and Bea and blocked opponent');
            if(command==='New call')await waitForLayout(()=>buttonReady('Audio call',true)&&buttonReady('Video call',true),
              'disabled call actions before selection');
          }
          if(selectRecipient){
            await waitForLayout(()=>buttonReady('Remove',false,'recipient-bea')&&buttonReady('Select',false,'recipient-peer')&&
              (state==='messages'?buttonReady('Open conversation'):buttonReady('Audio call')&&buttonReady('Video call')),
              'only Bea selected and communication actions enabled');
          }
          if(command.startsWith('Search games=')){
            const term=command.split('=')[1];
            await waitForLayout(()=>registered('Search games',term)&&
              registered('Tic-tac-toe')===(term==='Tic'),'game search results');
          }
          if(command==='Search people=Ada'){
            await waitForLayout(()=>registered('Search people','Ada')&&buttonReady('Select',false,'recipient-peer')&&!registered('recipient-bea')&&
              !registered('Unblock')&&!registered('Invite'),'filtered recipient list without unrelated invitations');
          }
        }
        if(globalThis.reviewConnected){
          const compact=commands.includes('Minimize');
          await waitForLayout(()=>globalThis.reviewIdentity===compact&&
            (Platform.OS==='web'||globalThis.reviewPainted===compact),'participant profile and media layout');
        }
        if(key==='thread+Emoji')await waitForLayout(()=>registered('🐶')&&registered('🐯'),'emoji buttons');
        if(key.startsWith('contacts+Search contacts=')){
          const term=commands[0].split('=')[1];
          await waitForLayout(()=>registered('Search contacts',term)&&!registered('contact-1')&&
            registered('contact-0')===(term==='Ada'),'filtered contacts');
        }
        if(state==='report-sent'||state==='report-queued'){
          await waitForLayout(()=>buttonReady('View conversation')&&buttonReady('Close')&&
            !registered('Allow and send'),'submitted report actions');
          if(Platform.OS==='ios'){
            await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));
          }
        }
        if(commands.includes('Request account deletion')){
          await waitForLayout(()=>buttonReady('Confirm account deletion')&&buttonReady('Keep my account'),
            'account deletion choices');
          if(state==='platform-edge-edit-disconnect'){
            globalThis.reviewDisconnect();
            await waitForLayout(()=>buttonReady('Confirm account deletion',true)&&buttonReady('Keep my account'),
              'disabled deletion and available cancellation after disconnect');
          }
        }
        await waitForDialogs();
        if(key==='messages+New chat'&&Platform.OS==='ios'){
          // The invite section can paint before the loaded recipient groups.
          await waitForLayout(()=>recipientGroups.has('Friends')&&recipientGroups.has('Random opponents'),
            'laid-out friends and random opponents in the recipient picker');
        }
        if(state==='avatars'){
          await waitForLayout(()=>avatars.size===2,'both account pictures');
        }
        if(state==='avatars-error')await waitForLayout(
          ()=>globalThis.reviewNotice==='Could not load profile pictures.','profile picture load error');
        const profileSaveError=key==='platform-edge-edit+Edit profile+Display name=Samantha+Save';
        if(profileSaveError){
          await waitForLayout(()=>globalThis.reviewNotice==='Could not update this profile.'&&
            registered('Display name','Samantha')&&buttonReady('Save'),'profile save error and editable draft');
        }
        if(commands.includes('Request account deletion')||(profileSaveError&&Dimensions.get('window').width<820)){
          // Keep the identity and actions together as the controls above the card change.
          await waitForLayout(()=>accountCardY!==undefined,'account card position');
          await delay(300);
          globalThis.reviewDialog.current.scrollTo({y:accountCardY,animated:false});
          // UIKit can still be displaying the untouched settings page
          // after the confirmation buttons report layout.
          if(Platform.OS==='ios'){
            await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));
          }
        }
        // The first native WebView can need several seconds to start.
        // A presented header alone is not evidence that the document loaded.
        if(state.startsWith('reader-')&&state!=='reader-privacy'&&Platform.OS!=='web'){
          const page='/'+state.slice(7);
          for(let tries=0;globalThis.reviewPageLoaded!==page&&tries<150;tries++)await delay(100);
          if(globalThis.reviewPageLoaded!==page)throw Error('Reader did not load '+page);
        }
        if(key==='shop'){
          // The Store shell mounts before the wallet and measured grid.
          await waitForLayout(()=>buttonReady('Manage equipped items')&&
            buttonReady('Preview: Ant')&&buttonReady('View details: Bat'),'wallet and Store cards');
          if(Platform.OS==='ios'){
            const visible=Dimensions.get('window').width<820?['Ant','Bat']:['Ant','Bat','Bee','Butterfly','Canary'];
            await waitForLayout(()=>visible.every(label=>storeArtwork.has(label)),'visible Store artwork');
          }
        }
        if(key==='shop+View details: Ant'){
          await waitForLayout(()=>buttonReady('Try in my look')&&buttonReady('Save favorite')&&
            buttonReady('Milestone rewards'),'Store item preview, favorite and reward actions');
        }
        if(key==='shop+Manage equipped items'){
          await waitForLayout(()=>registered('Hide equipped items'),'expanded equipped items');
          if(Platform.OS==='ios'){
            await waitForLayout(()=>equippedItems.has('avatar-bat'),'laid-out equipped Bat item');
            if(Dimensions.get('window').width>=1000){
              // The five cards share the first row in this fixture. The Store
              // header and item count can paint before that row mounts.
              await waitForLayout(()=>['Bee','Ant','Bat','Butterfly','Canary'].every(label=>storeArtwork.has(label)),
                'decoded artwork for all five Store cards');
            }
          }
        }
        if(Platform.OS==='ios'&&key==='shop+Names'){
          // The count can paint before the measured grid mounts its cards.
          const names=['sunset','arcade','pulse'];
          await waitForLayout(()=>names.every(name=>storeSamples.has('effect-'+name)&&
            buttonReady('Preview: '+name)),'laid-out Store name effects and preview actions');
          await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));
        }
        if(key==='shop-partial+More+Collections'){
          await waitForLayout(()=>registered('Try complete look')&&!registered('Close dialog'),'partial collection cards');
        }
        // These layouts can arrive before their rating text, reaction
        // animations and store labels reach the native compositor. Start the
        // settle interval only after that render has had a frame to paint.
        if(Platform.OS!=='web'&&(rewardScroll||state.startsWith('today-')||['platform-edge-analytics','platform-edge-stakes','platform-reactions',
          'shop','shop+Manage equipped items','platform-edge-region+Choose phone country or region',
          'messages+New chat','platform-edge-download','shop-partial+More+Collections',
          'seed-ranked','platform-saved-record','platform-edge-analytics-error'].includes(key))){
          await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())));
        }
        await delay(state.startsWith('reader-')?900:state==='tutorial'?1500:420);
        // Let native scroll indicators finish fading after programmatic edits
        // and wait for the game to fit itself to the measured stage.
        if(Platform.OS==='android')await delay(1000);
        // A busy simulator can acknowledge edits while the loader is still
        // on screen, particularly when dismissing the consent sheet.
        if(Platform.OS==='ios')await delay(state.startsWith('build')?2200:
          state.startsWith('platform-chat-')||state.startsWith('profile-')||state.startsWith('calls')||key==='platform-edge-stakes'||state==='guest'||['messages','thread','group','contacts'].includes(state)||
          commands.includes('game-vote-down')||commands.includes('Select all')?1250:200);
        if(keyboardField){
          await waitForLayout(()=>!Keyboard.isVisible()&&inviteScroll.current&&nativeInput(keyboardField),
            'clock input with keyboard closed');
          keyboard=await focusInviteClock(keyboardField);
        }
      }catch(error){failure=String(error);}
      const {width,height}=Dimensions.get('window');
      return {key,failure:renderError||failure,renderFailed:!!renderError,width,height,walkthroughStep,keyboard};
    });
  },[]);
  return <GestureHandlerRootView style={{flex:1}}>
    <SafeAreaProvider>
      {/* PageLayout insets the board itself. Its floating toolbar uses
          window coordinates and must not inherit another safe area. */}
      <SafeAreaView edges={screen?.key==='toolbar'?[]:undefined} style={{flex:1,backgroundColor:colors.background}}>
        <StatusBar barStyle="light-content"/>
        {screen}
      </SafeAreaView>
    </SafeAreaProvider>
  </GestureHandlerRootView>;
}
