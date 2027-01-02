import {pageLabels} from './pageLabels';
import {drawerItemCount,drawerItems,type DrawerItemId} from '../core/presentation';
import {badgeColor,CountBadge} from './CountBadge';
import {PresenceDot} from './Presence';
import {getItem} from '../platform/storage';
import type {Portal} from './context';
import React,{useEffect,useId,useState} from 'react';
import {Image,Platform,Pressable,StyleSheet,Text,View} from 'react-native';
import type {Account,AttentionCounts} from '../core/types';
import {recordDiagnosticEvent} from '../core/diagnostics';
import {copyText,unreadMessageLabel} from '../platform/i18n';
import {colors,registerStyleRebuild} from './components';
import Svg,{Defs,G,LinearGradient,Path,Stop} from 'react-native-svg';
import {candy} from './FunParty';
import {BoardInputPending} from './LoadingSpinner';

import {AgentMark} from './AgentMark';
import {NavigationGlyph} from './NavigationGlyph';
import {DOCKED_REPORT_BUTTON_WIDTH,splitMatchRemote} from './bugPosition';
import type {PageNavigation} from './pageHistory';

const drawerRowGap=5;

// Keep the speech bubble and crossed swords from assets/buildplay-logo.svg
// recognizable even where only the compact mark fits.
function FunMark({size}:{size:number}){
  const id=useId().replace(/:/g,'');
  return <Svg aria-hidden width={size} height={size} viewBox="0 0 64 64">
    <Defs><LinearGradient id={id} x1="0%" y1="0%" x2="75%" y2="100%">
      {candy.map((color,i)=><Stop key={color} offset={i/(candy.length-1)} stopColor={color}/>)}
    </LinearGradient></Defs>
    <Path fill={`url(#${id})`} d="M32 3C15 3 3 14 3 29c0 7 2 12 6 17L5 61l17-6c3 1 7 2 10 2 17 0 29-12 29-28S48 3 32 3Z"/>
    <G fill={colors.ink} stroke={colors.ink} strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round">
      <Path d="m18 15 6 2 20 22-3 3-21-21Zm28 0-6 2-7 8 3 4 8-8ZM27 31l-8 8 3 3 8-8Z"/>
      <Path fill="none" strokeWidth={3.5} d="m17 35 9 9m12 0 9-9m-27 6-4 4m28-4 4 4"/>
    </G>
  </Svg>;
}

type Actions={account:Account|null;baseUrl:string;unread:number;ready:boolean;onAccount:()=>void;onNotifications:()=>void;onStore:()=>void};
function AccountActions({account,baseUrl,unread,ready,onAccount,onNotifications,compact=false,tight=false,buttonWidth,only}:{compact?:boolean;tight?:boolean;buttonWidth?:number;only?:'notifications'|'account'}&Actions){
  const description=useId();
  const [failed,setFailed]=useState('');
  let picture='';
  try{if(account?.picture_url)picture=new URL(account.picture_url,baseUrl).href;}catch{}
  const kinds=only?[only]:(['notifications','account'] as const);
  return <>{kinds.map(kind=>{
    const bell=kind==='notifications',label=kind==='account'?pageLabels.account(!!account):pageLabels[kind]();
    const hint=bell?(unread?copyText('Unread notifications: {v0}',{v0:unread}):undefined):account?.display_name;
    return <Pressable key={kind} testID={`${compact?'toolbar':'header'}-${kind}`} accessibilityRole="button" accessibilityLabel={label} accessibilityHint={hint}
      {...(Platform.OS==='web'&&hint?{'aria-describedby':description+kind}:{})} disabled={!ready} onPress={bell&&account?onNotifications:onAccount}
      style={({pressed})=>[compact?s.iconButton:s.row,tight&&s.tightButton,buttonWidth===undefined?undefined:{width:buttonWidth},pressed&&s.pressed]}>
      <View style={s.icon}>{!bell&&picture&&failed!==picture?<Image source={{uri:picture}} onError={()=>setFailed(picture)} accessible={false} style={s.avatar}/>:<NavigationGlyph kind={kind} color={bell && unread > 0 ? badgeColor : undefined}/>}
        {kind==='account'&&<PresenceDot id={account?.canonical_user_id||account?.id} overlay/>}{bell&&<CountBadge count={unread}/>}</View>
      {!compact&&<Text style={s.text}>{label}</Text>}
      {Platform.OS==='web'&&hint&&<Text nativeID={description+kind} style={s.description}>{hint}</Text>}
    </Pressable>;
  })}</>;
}
export function ToolbarLinks({safeWidth,inMatch,onAgent,onMatchChat,matchChatOpen,onMatchDetails,detailsLabel,onGames,navigation,centered,turnStatus,turnPending,clock,reportControls,...actions}:Actions&{
  safeWidth:number;inMatch:boolean;onAgent?:()=>void;onMatchChat?:()=>void;matchChatOpen?:boolean;onMatchDetails?:()=>void;detailsLabel?:string;onGames:()=>void;navigation:PageNavigation;centered:boolean;turnStatus?:string;turnPending?:boolean;clock?:React.ReactNode;reportControls:React.ReactNode;
}){
  const {onBack,canGoBack,onForward}=navigation;
  const tight=safeWidth<(onAgent?380:336);
  const defaultButtonWidth=tight?s.tightButton.width:s.iconButton.width;
  const sharedRow=inMatch&&!centered&&!splitMatchRemote(safeWidth);
  // Reserve the dock margins and border, menu, replay buttons and status margins.
  const dockWidth=12+44+(sharedRow?5*44+16:0);
  const reportWidth=(inMatch?2:1)*DOCKED_REPORT_BUTTON_WIDTH;
  const available=safeWidth-dockWidth-reportWidth;
  const club=actions.account?.account_type==='club';
  const returnLabel=club?'Back to club':copyText('Back to games');
  const requiredButtons=(club?1:3)+Number(!!onAgent)+Number(!!onForward)+Number(!!onMatchDetails);
  // Drop the games shortcut first, then chat, before shrinking the remaining targets.
  const showChat=!!onMatchChat&&available>=(requiredButtons+1)*defaultButtonWidth;
  const buttonCount=requiredButtons+Number(showChat);
  const markSize=centered?18:28;
  const logoWidth=markSize+2*s.brand.paddingHorizontal;
  const showBrand=!inMatch||centered||available>=buttonCount*s.iconButton.width+logoWidth;
  const brandWidth=showBrand?logoWidth:0;
  const buttonWidth=(inMatch||onForward)&&!centered
    ? Math.max(24,Math.min(defaultButtonWidth,Math.floor((available-brandWidth)/buttonCount)))
    : defaultButtonWidth;
  const actionWidth=buttonCount*buttonWidth+reportWidth;
  const wordmarkWidth=88;
  const remaining=safeWidth-dockWidth-actionWidth-brandWidth;
  const short=safeWidth<(inMatch?480:390)||(sharedRow&&remaining-wordmarkWidth<160)||
    Boolean(onForward&&!centered&&remaining<wordmarkWidth);
  const historyButton=(kind:'back'|'forward',onPress:()=>void,disabled:boolean)=><Pressable
    testID={`toolbar-${kind}`} accessibilityRole="button" accessibilityLabel={pageLabels[kind]()} disabled={disabled}
    onPress={onPress} style={({pressed})=>[s.iconButton,{width:buttonWidth},pressed&&s.pressed,disabled&&s.disabled]}>
    <NavigationGlyph kind={kind}/>
  </Pressable>;
  const historyButtons=<>
    {historyButton('back',onBack,!actions.ready||!canGoBack)}
    {onForward&&historyButton('forward',onForward,!actions.ready)}
  </>;
  const fun=actions.account?.theme==='fun';
  const brand=showBrand&&<Pressable accessibilityRole="button" accessibilityLabel={club?'BuildPlay · '+returnLabel:'BuildPlay'} accessibilityHint={club?undefined:returnLabel}
    testID="toolbar-brand" onPress={onGames} style={({pressed})=>[s.brand,centered&&s.centerBrand,pressed&&s.pressed]}>
    {fun?<FunMark size={markSize}/>:<Image accessible={false} source={require('../../assets/home-mark.png')} style={{width:markSize,height:markSize}}/>}
    {!short&&<Text numberOfLines={1} style={s.wordmark}>{fun?Array.from('BuildPlay',(letter,i)=>
      <Text key={i} style={{color:candy[i%candy.length]}}>{letter}</Text>):'BuildPlay'}</Text>}
    {centered&&<Text testID="toolbar-return-label" numberOfLines={1} style={s.brandReturn}>{returnLabel}</Text>}
  </Pressable>;
  const agent=onAgent&&<Pressable testID="toolbar-agent" accessibilityRole="button" accessibilityLabel={copyText('Personal agent')}
    style={({pressed})=>[s.iconButton,{width:buttonWidth},pressed&&s.pressed]} onPress={onAgent}><AgentMark/></Pressable>;
  const minWidth=actionWidth+brandWidth+(sharedRow&&!short?wordmarkWidth:0);
  return <View pointerEvents="box-none" style={[s.toolbar,centered?s.wideToolbar:{minWidth}]}>
    {centered&&<View pointerEvents="box-none" style={s.centerNavigation}>{historyButtons}</View>}
    {centered?<View pointerEvents="box-none" style={s.toolbarCenter}>
      {brand}
      {(turnPending||turnStatus)&&<View style={s.turnStatusLine}>
        {turnPending?<BoardInputPending/>:Platform.OS==='web'
          ? <span data-testid="history-status" aria-live="polite" title={turnStatus} dir="auto"
              style={{...s.turnStatus,lineHeight:'13px',display:'-webkit-box',WebkitLineClamp:2,WebkitBoxOrient:'vertical',overflow:'hidden',overflowWrap:'anywhere'}}>{turnStatus}</span>
          : <Text testID="history-status" accessibilityLiveRegion="polite" numberOfLines={2} style={s.turnStatus}>{turnStatus}</Text>}
      </View>}
    </View>:<>{historyButtons}{brand}{agent}</>}
    {centered?clock:<View style={{flex:1}}/>}
    {centered&&agent}
    {onMatchDetails&&<Pressable testID="match-details-button" accessibilityRole="button" accessibilityLabel={detailsLabel??copyText('Match details')}
      style={({pressed})=>[s.iconButton,{width:buttonWidth},pressed&&s.pressed]} onPress={onMatchDetails}><NavigationGlyph kind="info"/></Pressable>}
    {showChat&&<Pressable testID="toolbar-match-chat" accessibilityRole="button" accessibilityLabel={copyText('Chats')} accessibilityState={{expanded:matchChatOpen}}
      style={[s.iconButton,{width:buttonWidth}]} onPress={onMatchChat}><NavigationGlyph kind="chats"/></Pressable>}
    {reportControls}
    {!club&&<AccountActions {...actions} compact tight={tight} buttonWidth={buttonWidth}/>}
  </View>;
}
type Destination='games'|'matches'|'chats'|'calls'|'store'|'daily-seed'|'streak'|'leaderboard'|'record'|'build'|'feedback'|'approvals'|'analytics';

function DrawerItem({kind,open,selected,count=0,missed=0,disabled=false}:{
  kind:Exclude<Destination,'feedback'>;open:()=>void;selected:boolean;count?:number;missed?:number;disabled?:boolean;
}){
  const description=useId();
  const label=pageLabels[kind]();
  const hint=count<=0?undefined:
    kind==='chats'?[count>missed?unreadMessageLabel(count-missed):'',missed?missed+' · '+copyText('Missed'):''].filter(Boolean).join(', '):
    kind==='calls'?count+' · '+copyText('Missed'):
    kind==='streak'?copyText('Complete any one mission to keep your streak.'):
    count+' · '+copyText(kind==='matches'?'Your turn':kind==='approvals'?'Awaiting approval':'Waiting for your reply');
  const color=selected?colors.accent:colors.text;
  return <Pressable testID={`header-${kind}`} accessibilityRole="button" accessibilityLabel={label}
    disabled={disabled} accessibilityState={{selected}} accessibilityHint={hint}
    {...(Platform.OS==='web'&&selected?{'aria-current':'page' as const}:{})}
    {...(Platform.OS==='web'&&hint?{'aria-describedby':description}:{})}
    onPress={()=>{recordDiagnosticEvent('press',{label});open();}}
    style={({pressed})=>[s.row,selected&&s.selected,pressed&&s.pressed]}>
    <View style={s.icon}>
      <NavigationGlyph kind={kind==='approvals'?'check':kind} color={color}/>
      <CountBadge count={count}/>
    </View>
    <Text style={[s.text,{color}]}>{label}</Text>
    {Platform.OS==='web'&&hint&&<Text nativeID={description} style={s.description}>{hint}</Text>}
  </Pressable>;
}

export function TrustedDrawerItems({selected,approvals,onApprovals,onAnalytics}:{
  selected:Destination;approvals:number;onApprovals:()=>void;onAnalytics:()=>void;
}){
  return <View testID="trusted-drawer-items" style={{gap:drawerRowGap}}>
    <DrawerItem kind="approvals" count={approvals}
      selected={selected==='approvals'} open={onApprovals}/>
    <DrawerItem kind="analytics"
      selected={selected==='analytics'} open={onAnalytics}/>
  </View>;
}

type ClubClient={client:Pick<Portal['actions'],'request'>};
function ClubLinks({account,baseUrl,client}:Pick<Actions,'account'|'baseUrl'>&ClubClient){
  const [available,setAvailable]=useState(false);
  const [legacy,setLegacy]=useState(false);
  const [error,setError]=useState(false);
  useEffect(()=>{
    let active=true;
    const read=()=>{void getItem('buildplay.clubs.available').then(value=>{
      if(active)setAvailable(value==='1');
    }).catch(()=>{});};
    read();
    window.addEventListener('storage',read);
    if(account&&baseUrl===location.origin){
      // This optional lookup and the drawer's own retry must leave page notices alone.
      void client.request('GET','/me/legacy-clubs',undefined,'inline')
        .then(data=>{if(active)setLegacy(data.available);}).catch(()=>{});
    }
    return ()=>{active=false;window.removeEventListener('storage',read);};
  },[account?.id,baseUrl]);
  const move=async()=>{
    try{
      const ticket=await client.request('POST','/me/legacy-clubs',undefined,'inline');
      window.sessionStorage.setItem('buildplay.clubs.transfer',JSON.stringify(ticket));
      window.location.assign('/clubs#transfer');
    }catch{setError(true);}
  };
  return <>
    {available&&<Pressable accessibilityRole="link" style={s.row} onPress={()=>window.location.assign('/clubs')}>
      <View style={s.icon}><NavigationGlyph kind="matches"/></View><Text style={s.text}>My clubs</Text>
    </Pressable>}
    {legacy&&<Pressable accessibilityRole="button" style={s.row} onPress={move}>
      <View style={s.icon}><NavigationGlyph kind="matches"/></View>
      <Text style={s.text}>{error?'Retry moving my clubs':'Move my clubs to a separate login'}</Text>
    </Pressable>}
  </>;
}

export function PortalDrawerItems({client,menu=drawerItems,onGames,onMatches,onChats,onCalls,onDailySeed,onStreak,onLeaderboard,onRecord,onBuild,selected,attention,...actions}:Actions&ClubClient&{
  menu?:readonly DrawerItemId[];onGames:()=>void;onMatches:()=>void;onChats:()=>void;onCalls:()=>void;onDailySeed:()=>void;onStreak:()=>void;onLeaderboard:()=>void;onRecord:()=>void;onBuild:()=>void;selected:Destination;attention:AttentionCounts|null;
}){
  const links = {
    chats:onChats, calls:onCalls, games:onGames, matches:onMatches,
    'daily-seed':onDailySeed, streak:onStreak, leaderboard:onLeaderboard, record:onRecord, build:onBuild, store:actions.onStore,
  } as const;
  return <View testID="drawer-items" style={{gap:drawerRowGap}}>
    {menu.filter(kind=>(kind!=='calls'||!menu.includes('chats')) && kind!=='daily-seed').map(kind=>{
      const missed=kind==='chats'&&menu.includes('calls')?attention?.calls??0:0;
      const count=drawerItemCount(kind,attention,actions.unread)+missed;
      if(kind==='account'||kind==='notifications')
        return <AccountActions key={kind} {...actions} unread={count} only={kind}/>;
      return <DrawerItem key={kind} kind={kind} open={links[kind]} disabled={kind==='store'&&!actions.ready}
        missed={missed} selected={selected===kind||(kind==='chats'&&selected==='calls')||(kind==='build'&&selected==='feedback')} count={count}/>;
    })}
    {Platform.OS==='web'&&<ClubLinks client={client} key={actions.account?.id} account={actions.account} baseUrl={actions.baseUrl}/>}
  </View>;
}
// Reserve room on either side of the centered wordmark for the longest
// localized return label, keeping navigation outside the entire press target.
const centerHalfWidth=184;
const buildStyles=()=>StyleSheet.create({
  toolbar:{flex:1,minWidth:0,height:44,alignSelf:'flex-start',flexDirection:'row',alignItems:'center'},
  wideToolbar:{position:'absolute',left:0,right:0,top:0,justifyContent:'flex-end'},
  toolbarCenter:{position:'absolute',left:'50%',marginLeft:-centerHalfWidth,width:2*centerHalfWidth,height:44,alignItems:'center',justifyContent:'center'},
  centerNavigation:{position:'absolute',right:'50%',marginRight:centerHalfWidth,top:0,flexDirection:'row'},
  centerBrand:{height:18,width:'100%',justifyContent:'center'},
  turnStatusLine:{flexDirection:'row',alignItems:'center',justifyContent:'center',gap:4,maxWidth:'100%'},
  turnStatus:{flexShrink:1,fontSize:13,lineHeight:13,fontWeight:'600',color:colors.text,maxWidth:'100%',textAlign:'center'},
  brandReturn:{position:'absolute',right:0,maxWidth:centerHalfWidth-54,fontSize:12,color:colors.text,textDecorationLine:'underline'},
  brand:{height:44,flexDirection:'row',alignItems:'center',gap:5,paddingHorizontal:4,flexShrink:1},
  description:{position:'absolute',width:1,height:1,overflow:'hidden',opacity:0},
  wordmark:{color:colors.text,fontSize:17,letterSpacing:-.6,fontWeight:'800',flexShrink:1},
  iconButton:{width:40,height:44,alignItems:'center',justifyContent:'center'},
  tightButton:{width:36},disabled:{opacity:.35},
  row:{minHeight:44,paddingHorizontal:14,gap:12,borderRadius:8,flexDirection:'row',alignItems:'center'},
  icon:{width:26,height:26,alignItems:'center',justifyContent:'center'},
  avatar:{width:26,height:26,borderRadius:13},
  text:{fontSize:15,fontWeight:'600',color:colors.text},selected:{backgroundColor:colors.selectedBackground},pressed:{backgroundColor:colors.raised},
});
let s=buildStyles();
registerStyleRebuild(()=>{s=buildStyles();});
