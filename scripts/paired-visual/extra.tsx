import React from 'react';
import {Platform,ScrollView,View,useWindowDimensions} from 'react-native';
import {PageContent,PageLayout} from './src/ui/PageLayout';
import {Context} from './src/ui/context';
import {presentation} from './src/core/presentation';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {BugButton} from './src/ui/BugButton';
import {matchDockSize} from './src/ui/bugPosition';
import {createCases} from './pairedCases';
import {ContactSelection} from './src/ui/ContactSelection';
import {ToolbarLinks,PortalDrawerItems,TrustedDrawerItems} from './src/ui/PortalHeader';
import {Catalog} from './src/ui/screens';
import {CatalogViewport} from './src/ui/catalog-viewport';
import {Walkthrough} from './src/ui/Walkthrough';
import {AccountDialog} from './src/ui/AccountDialog';
import {id,services} from './service';
import {CallOverlay} from './src/ui/CallOverlay';
import {PlayerInteractions} from './src/ui/PlayerInteractions';
import {Chats,Calls} from './src/ui/Chats';
import {SafetyReport} from './src/ui/SafetyReport';
import {DailySeedPage} from './src/ui/DailySeed';
import {Record as PlayerRecord} from './src/ui/Record';
import {Build,Approvals} from './src/ui/Build';
import {AvatarPicker} from './src/ui/AvatarPicker';
import {BugReportForm} from './src/ui/BugReporter';
import {NotificationPrompt,NotificationPreferences,NotificationInbox} from './src/ui/Notifications';
import {PublicPageDialog} from './src/ui/PublicPageDialog';
import {PrivacyDialog} from './src/ui/PrivacyDialog';
import {GameInstructions} from './src/ui/GameInstructions';
import {GameSearch} from './src/ui/GameSearch';
import {Title,Dialog} from './src/ui/components';
import {Leaderboard} from './src/ui/Leaderboard';
import {Store} from './src/ui/Store';
import {AcquisitionTables} from './src/ui/Analytics';
import {AutomaticSettings,useAutomaticPrompt} from './src/ui/AutomaticReports';
import {EntryState} from './entryState';
import {BuildSharingSettings,AIConfirmation} from './src/ui/AIConsent';
import animals from './animals.json';
import backgrounds from './visual-backgrounds.json';
import starter from './src/core/bundled-tictactoe.json';

function ErrorReportPrompt(){
  const {askForReports,reportPrompt}=useAutomaticPrompt('review');
  React.useEffect(()=>{void askForReports();},[askForReports]);
  return reportPrompt;
}
// A retried run must still reach consent even after an earlier submission.
const session=Date.now();
const noop=()=>{};
const game={...starter,id:'bundled-tictactoe',version:1};
const players=['Ada','Sam','Alex','Bea','Noah'];
const people=players.map((name,i)=>({name,identifiers:[name.toLowerCase()+'@example.test', '+1 212 555 010'+i]}));
function SavingContacts(){
  const [saving,setSaving]=React.useState(false);
  return <ContactSelection rows={people} busy={saving} close={noop} save={async book=>{
    if(book.length!==people.length||book.some((row,i)=>row!==people[i]))throw Error('Unexpected contact selection');
    // Keep the real Import action pending for the lifetime of this fixture.
    setSaving(true);
    await new Promise<void>(()=>{});
  }}/>;
}
const entries=players.map((display_name,i)=>({user_id:i===1?'sample':String(i),display_name,rank:i+1,
  picture_url:Object.values(animals)[i],wins:10-i,draws:1,losses:i,tokens_earned:[22,11,7,2,1][i]}));
const shop=Object.entries(animals).slice(0,5).map(([name,picture],i)=>({
  id:'avatar-'+name,name:name[0].toUpperCase()+name.slice(1),price:[1,4,10,20,30][i],
  picture,kind:'avatar',rarity:i<2?'Common':'Rare',
})).concat(backgrounds.slice(0,5).map(bg=>({kind:'background',name:bg.name,id:'background-'+bg.id,picture:bg.uri,price:20,rarity:'Rare'})));
shop.push(...['tide','bamboo','orbit'].map(name=>({kind:'frame',id:'frame-'+name,name,price:15,rarity:'Rare'})),
  ...['sunset','arcade','pulse'].map(name=>({kind:'name_effect',id:'effect-'+name,name,price:12,rarity:'Rare'})));
const seasonal=['snow-leopard','leafy-seadragon','red-panda','sugar-glider'].map(name=>({
  id:'avatar-animal-'+name,name:name.split('-').map(word=>word[0].toUpperCase()+word.slice(1)).join(' '),
  kind:'avatar',picture:animals[name],price:12,rarity:'Rare',
})).concat(['frost','blossom'].map(name=>({id:'frame-'+name,name,kind:'frame',price:15})),
  ['glow','neon','signature'].map(name=>({id:'effect-'+name,name,kind:'name_effect',price:12})),
  ['aqua','ember','violet'].map((name,i)=>({id:'name-'+name,name,kind:'name_color',price:8,color:['#99eafd','#ffa581','#c6aaff'][i]})));
const items=[
  {event:'turn',title:'Your turn',body:'Ada made a move in Tic-tac-toe.',url:'/match/abcd'},
  {event:'invite',title:'Invitation to play',body:'Bea invited you to play.',url:'/match/efgh'},
  {event:'photo',title:'New message',body:'Alex sent a photo.',url:'/portal#chat=alex'},
].map((item,i)=>({...item,id:String(i),created_at:new Date(Date.now()-(i+1)*60000).toISOString()}));

// Match the board-visible toolbar branch in App, including its width
// breakpoints, reserved space, history controls and report controls.
function GameToolbar({account,baseUrl,viewport}){
  const {width}=useWindowDimensions();
  const insets=useSafeAreaInsets();
  const centered=width>=1160;
  const Board=React.useMemo(()=>createCases('platform-saved-result'),[]);
  const scrollRef=React.useRef(null);
  const toolbar=<BugButton toolbarLinks={(reportControls,safeWidth)=><ToolbarLinks safeWidth={safeWidth} inMatch account={account}
        baseUrl={baseUrl} ready unread={3} navigation={{onBack:()=>false,canGoBack:false}} centered={centered} reportControls={reportControls}
        turnStatus={centered?'You won':undefined}
        onGames={noop} onAccount={noop} onNotifications={noop} onStore={noop}/>}
      menuLabel="Match menu" onMenuPress={noop} onToggleFocus={noop} matchStatus={centered?undefined:'You won'}
      history={{total:5,atEnd:true,endDisabled:true,onStart:noop,onPrevious:noop,onPlayPause:noop,onNext:noop,onEnd:noop}}/>;
  return <PageLayout page={null} toolbar={toolbar} headerHeight={matchDockSize(width,insets,true).height+4}
    callHeight={0} scrollRef={scrollRef} catalog={viewport} overlays={null}>
    <View style={{flex:1}}><Board/></View>
  </PageLayout>;
}

export function Extra({state}){
  // Each independent capture starts with a fresh learner's progress.
  const tourId=React.useId();
  const viewport=React.useMemo(()=>new CatalogViewport(()=>null),[]);
  const {width,height}=useWindowDimensions();
  React.useLayoutEffect(()=>viewport.resize(height),[viewport,height]);
  const account=state==='login'||state==='signin'?null:{id:state.startsWith('build-')?state+session:'sample',display_name:'Sam',picture_url:animals.bat,linked:[]};
  const service=services(state);
  const recipientProfile=state.startsWith('profile-');
  const actions={
    ...service,observeGamesCarousel:noop,requestCode:async()=>({verification_id:"test"}),
    async request(method,path){
      if(path.startsWith('/leaderboard')){
        if(state==='leaders-error')throw Error('Rankings unavailable');
        // Sam's past opponent Ada and friend Bea remain in the filtered list.
        const scope=path.includes('scope=friends')?'friends':'global';
        const rows=scope==='friends'?entries.filter(row=>['Ada','Sam','Bea'].includes(row.display_name)):entries;
        return {scope,entries:state==='leaders-empty'?[]:rows};
      }
      if(path==='/store/cosmetics')return state==='shop-seasonal'?[...shop,...seasonal]:shop;
      if(path==='/users/me/store')return {token_balance:state==='shop-empty'?0:19,owned_cosmetic_ids:['avatar-bat'],equipped_cosmetic_ids:['avatar-bat']};
      if(path==='/users/sample')return account;
      return service.request(method,path);
    },
    suggestGames:async()=>[],refresh:noop,
  };
  const p={account,categoryGames:{},accounts:[],...(recipientProfile||state==='calls-answered'?{messengerAvailable:true}:{}),
    // Use a resolved, empty provider list for the guest-only login.
    authConfig:state==='login'?{oauth_providers:[]}:state==='signin'?{phone_login_enabled:true,email_login_enabled:true}:
      recipientProfile||['messages','people-failed','thread','group'].includes(state)?{google_client_id:'visual-fixture'}:{},network:true,actions,baseUrl:'http://127.0.0.1:8734',
    notifications:items,locale:'en-US',chatDrafts:[],ready:true,
    notificationPrompt:true,notificationPromptReady:true,creationReminder:state==='prompt-match',
    profile:{id:'sample',notifications_enabled:state!=='preferences-off'},
    savedAddressBook:{found:[],unmatched:people.slice(3)},supportsSavedContacts:true,games:[game],savedGames:[game],myMatches:[],localMatches:[],
    savedGamesReady:true,recentGamesReady:true,catalogRowsReady:true,
    recentGames:[game],popularGames:[game],profiles:{},gameCategories:[],cursors:{},presentation:presentation({})};
  const value={p,notificationDelivery:{busy:false,status:{permission:'granted',enabled:true}},run:async task=>task(),openAccount:noop,notify:noop,navigate:noop,openGame:noop};
  return <Context.Provider value={value}>
    {state==='toolbar'?<GameToolbar account={account} baseUrl={p.baseUrl} viewport={viewport}/>:
     state==='audio'||state==='video'?<CallOverlay call={{room:'test',id:'connection',video:state==='video',members:{sample:'Sam',peer:'Old name'}}}
       readyToPlay onParticipants={noop} hangup={noop} play={noop} onControlsHeight={globalThis.reviewCallControls} headerClearance={54}/>:
     state.startsWith('calls')?<PlayerInteractions>
       <Calls readable onCall={noop} onMessage={noop}/>
     </PlayerInteractions>:
     recipientProfile?<PlayerInteractions>
       <Chats fill initialRoom="" friend="" friendCode="" openInvite={noop} onCall={noop}/>
     </PlayerInteractions>:
     ['messages','thread','group','people-failed'].includes(state)?<Chats fill
       initialRoom={state==='thread'?'a'.repeat(64):state==='group'?'b'.repeat(64):''}
       friend="" friendCode="" openInvite={noop} onCall={noop}/>:
     state.startsWith('prompt')?<NotificationPrompt/>:
     state.startsWith('report')?<Dialog visible title="Report a bug" onClose={noop}>
       <BugReportForm p={p} screenshot={null} captureError={state==='report-screen'?'Capture timed out. You can still send the report.':''}
         captured={{context:{},capturedAt:new Date().toISOString(),started:0,captureMs:0}}
         draft={{current:'The last move is hard to see.'}} inputRef={{current:null}} onClose={noop} onSent={noop} onFeedback={noop}/>
     </Dialog>:
     state==='contacts-busy'?<SavingContacts/>:
     state.startsWith('contacts')?<ContactSelection rows={state==='contacts-empty'?[]:people} busy={false} close={noop} save={noop}/>:
     state.startsWith('reader-')?<PublicPageDialog page={{id:'/'+state.slice(7),lang:'en'}} onClose={noop} onNavigate={noop} onAccount={noop}/>:
     state==='auto-prompt'?<ErrorReportPrompt/>:
     state.startsWith('privacy')?<PrivacyDialog visible onClose={noop}/>:
     state==='tutorial'?<ScrollView contentContainerStyle={{alignItems:'center'}}>
       <View style={{width:'100%',maxWidth:1240,padding:width<600?14:28}}>
         <Walkthrough game={{...game,id:game.id+session+tourId}} data={game.walkthrough} viewportHeight={height-110} onExit={noop}/>
       </View>
     </ScrollView>:state==='login'||state==='signin'?<AccountDialog visible onClose={noop}/>:
     state==='inbox'?<NotificationInbox visible onClose={noop} onOpen={noop}/>:
     state==='consent'?<AIConfirmation busy={false} confirm={noop} cancel={noop}/>:
     state==='menu'||state==='trusted'?<Dialog visible drawer title="Menu" onClose={noop}
       drawerFooter={state==='trusted'?<TrustedDrawerItems approvals={2} selected="games"/>:null}>
       <PortalDrawerItems client={p.actions} account={account} selected="games" baseUrl={p.baseUrl} ready unread={3}
         attention={{matches:1,feedback:2,chats:1,calls:2,streak:1}}/>
     </Dialog>:
     state.startsWith('today-')?<ScrollView showsVerticalScrollIndicator={Platform.OS!=='android'}><PageContent page="daily-seed"><DailySeedPage/></PageContent></ScrollView>:
     state.startsWith('record')?<ScrollView showsVerticalScrollIndicator={Platform.OS!=='android'}><PageContent page="record"><PlayerRecord/></PageContent></ScrollView>:
     state.startsWith('approvals')?<ScrollView showsVerticalScrollIndicator={Platform.OS!=='android'}><PageContent page="approvals"><Approvals selected="" onSelect={noop}/></PageContent></ScrollView>:
     state.startsWith('build')?<ScrollView showsVerticalScrollIndicator={Platform.OS!=='android'}><PageContent page="build"><Build selected="" onSelect={noop} readable={false} onGame={noop}/></PageContent></ScrollView>:
     state==='catalog'?<ScrollView showsVerticalScrollIndicator={Platform.OS!=='android'}><PageContent page="games"><Catalog viewport={viewport}/></PageContent></ScrollView>:
     state.startsWith('leaders')?<ScrollView showsVerticalScrollIndicator={Platform.OS!=='android'}><PageContent page="leaderboard"><Leaderboard/></PageContent></ScrollView>:
     state.startsWith('shop')?<ScrollView showsVerticalScrollIndicator={Platform.OS!=='android'}><PageContent page="store"><Store/></PageContent></ScrollView>:
     <ScrollView contentContainerStyle={{padding:14,gap:14}}>
       {['start','storage','invitation'].includes(state)?<EntryState state={state}/>:
        state==='automatic'?<AutomaticSettings base={p.baseUrl} account={{...p.account,id:state}}/>:
        state.startsWith('sharing')?<BuildSharingSettings base={p.baseUrl} account={{...p.account,id:state}}/>:
        state==='acquisition'?<AcquisitionTables locale="en-US" data={{total:14,sources:{match:4,chat:3,direct:7},logins:{apple:5,google:5,email:2,none:2}}}/>:
        state.startsWith('safety')?<SafetyReport reference="test" player="peer"/>:
        state.startsWith('avatars')?<AvatarPicker/>:
        state.startsWith('preferences')?<NotificationPreferences/>:
        state==='detail'?<Build selected={id} onSelect={noop} readable={false} onGame={noop}/>:
        state==='search'?<GameSearch/>:
        state==='instructions'?<><Title>{game.name}</Title><GameInstructions game={{...game,tutorial_text:game.description}}/></>:null}
     </ScrollView>}
  </Context.Provider>;
}
