import {pageLabels} from './pageLabels';
import {drawerItemCount,drawerItems,type DrawerItemId} from '../core/presentation';
import {badgeColor,CountBadge} from './CountBadge';
import {PresenceDot} from './Presence';
import React,{useId,useState} from 'react';
import {Image,Platform,Pressable,StyleSheet,Text,View,useWindowDimensions} from 'react-native';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import type {Account,AttentionCounts} from '../core/types';
import {recordDiagnosticEvent} from '../core/diagnostics';
import {copyText,unreadMessageLabel} from '../platform/i18n';
import {colors} from './components';

import {AgentMark} from './AgentMark';
import {NavigationGlyph} from './NavigationGlyph';
import {DOCKED_REPORT_BUTTON_WIDTH,splitMatchRemote} from './bugPosition';
import type {PageNavigation} from './pageHistory';

const drawerRowGap=5;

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
export function ToolbarLinks({onAgent,onMatchChat,onGames,navigation,centered,turnStatus,clock,reportControls,...actions}:Actions&{
  onAgent?:()=>void;onMatchChat?:()=>void;onGames:()=>void;navigation:PageNavigation;centered:boolean;turnStatus?:string;clock?:React.ReactNode;reportControls:React.ReactNode;
}){
  const {width}=useWindowDimensions(),insets=useSafeAreaInsets();
  const {onBack,canGoBack,onForward}=navigation;
  const safeWidth=width-insets.left-insets.right;
  const tight=safeWidth<(onAgent?380:336);
  const tiny=!!onAgent&&!!onMatchChat&&safeWidth<360;
  const markSize=centered||tiny?18:28;
  const defaultButtonWidth=tiny?28:tight?s.tightButton.width:s.iconButton.width;
  const buttonCount=3+Number(!!onAgent)+Number(!!onMatchChat)+Number(!!onForward);
  const reportWidth=(onMatchChat?2:1)*DOCKED_REPORT_BUTTON_WIDTH;
  const brandWidth=markSize+2*s.brand.paddingHorizontal;
  // The dock uses 10px of side margins, a 2px border, and a 44px menu
  // slot. The five game replay buttons share the row in wide layouts.
  const dockWidth=12+44*(onMatchChat&&!splitMatchRemote(safeWidth)?6:1);
  const buttonWidth=onForward&&!centered
    ? Math.max(24,Math.min(defaultButtonWidth,Math.floor((safeWidth-dockWidth-reportWidth-brandWidth)/buttonCount)))
    : defaultButtonWidth;
  const actionWidth=buttonCount*buttonWidth+reportWidth+(tiny&&!onForward?16:0);
  // The turn summary and links share the remaining row equally. Reserve
  // the full wordmark on the links side only if the summary still has
  // 160px plus its two 8px margins with all five replay buttons present.
  const sharedRow=onMatchChat&&!centered&&!splitMatchRemote(safeWidth);
  const wordmarkWidth=88;
  const short=safeWidth<(onMatchChat?480:390)||Boolean(sharedRow&&safeWidth-dockWidth-actionWidth-brandWidth-wordmarkWidth<176)||
    Boolean(onForward&&!centered&&safeWidth-dockWidth-actionWidth-brandWidth<88);
  const historyButton=(kind:'back'|'forward',onPress:()=>void,disabled:boolean)=><Pressable
    testID={`toolbar-${kind}`} accessibilityRole="button" accessibilityLabel={pageLabels[kind]()} disabled={disabled}
    onPress={onPress} style={({pressed})=>[s.iconButton,{width:buttonWidth},pressed&&s.pressed,disabled&&s.disabled]}>
    <NavigationGlyph kind={kind}/>
  </Pressable>;
  const historyButtons=<>
    {historyButton('back',onBack,!actions.ready||!canGoBack)}
    {onForward&&historyButton('forward',onForward,!actions.ready)}
  </>;
  const brand=<Pressable accessibilityRole="button" accessibilityLabel="BuildPlay" accessibilityHint={copyText('Back to games')}
    testID="toolbar-brand" onPress={onGames} style={({pressed})=>[s.brand,centered&&s.centerBrand,pressed&&s.pressed]}>
    <Image accessible={false} source={require('../../assets/home-mark.png')} style={{width:markSize,height:markSize}}/>{!short&&<Text numberOfLines={1} style={s.wordmark}>BuildPlay</Text>}
    {centered&&<Text testID="toolbar-return-label" numberOfLines={1} style={s.brandReturn}>{copyText('Back to games')}</Text>}
  </Pressable>;
  const agent=onAgent&&<Pressable testID="toolbar-agent" accessibilityRole="button" accessibilityLabel={copyText('Personal agent')}
    style={({pressed})=>[s.iconButton,{width:buttonWidth},pressed&&s.pressed]} onPress={onAgent}><AgentMark/></Pressable>;
  const minWidth=actionWidth+brandWidth+(sharedRow&&!short?wordmarkWidth:0);
  return <View pointerEvents="box-none" style={[s.toolbar,centered?s.wideToolbar:{minWidth}]}>
    {centered&&<View pointerEvents="box-none" style={s.centerNavigation}>{historyButtons}</View>}
    {centered?<View pointerEvents="box-none" style={s.toolbarCenter}>
      {brand}
      {turnStatus&&(Platform.OS==='web'
        ? <span data-testid="history-status" aria-live="polite" title={turnStatus} dir="auto"
            style={{...s.turnStatus,lineHeight:'13px',display:'-webkit-box',WebkitLineClamp:2,WebkitBoxOrient:'vertical',overflow:'hidden',overflowWrap:'anywhere'}}>{turnStatus}</span>
        : <Text testID="history-status" accessibilityLiveRegion="polite" numberOfLines={2} style={s.turnStatus}>{turnStatus}</Text>)}
    </View>:<>{historyButtons}{brand}{agent}</>}
    {centered?clock:<View style={{flex:1}}/>}
    {centered&&agent}
    {onMatchChat&&<Pressable testID="toolbar-match-chat" accessibilityRole="button" accessibilityLabel={copyText('Chats')}
      style={[s.iconButton,{width:buttonWidth}]} onPress={onMatchChat}><NavigationGlyph kind="chats"/></Pressable>}
    {reportControls}
    <AccountActions {...actions} compact tight={tight} buttonWidth={onForward?buttonWidth:undefined}/>
  </View>;
}
type Destination='games'|'matches'|'chats'|'calls'|'store'|'daily-seed'|'streak'|'leaderboard'|'record'|'build'|'feedback'|'approvals'|'analytics';

function DrawerItem({kind,open,selected,count=0,disabled=false}:{
  kind:Exclude<Destination,'feedback'>;open:()=>void;selected:boolean;count?:number;disabled?:boolean;
}){
  const description=useId();
  const label=pageLabels[kind]();
  const hint=count<=0?undefined:
    kind==='chats'?unreadMessageLabel(count):
    kind==='calls'?count+' · '+copyText('Missed'):
    kind==='streak'?copyText('Finish one mission today to keep your streak.'):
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

export function PortalDrawerItems({menu=drawerItems,onGames,onMatches,onChats,onCalls,onDailySeed,onStreak,onLeaderboard,onRecord,onBuild,selected,attention,...actions}:Actions&{
  menu?:readonly DrawerItemId[];onGames:()=>void;onMatches:()=>void;onChats:()=>void;onCalls:()=>void;onDailySeed:()=>void;onStreak:()=>void;onLeaderboard:()=>void;onRecord:()=>void;onBuild:()=>void;selected:Destination;attention:AttentionCounts|null;
}){
  const links = {
    chats:onChats, calls:onCalls, games:onGames, matches:onMatches,
    'daily-seed':onDailySeed, streak:onStreak, leaderboard:onLeaderboard, record:onRecord, build:onBuild, store:actions.onStore,
  } as const;
  return <View testID="drawer-items" style={{gap:drawerRowGap}}>
    {menu.filter(kind=>kind!=='daily-seed' && (kind!=='leaderboard'||!menu.includes('streak'))).map(kind=>{
      const count=drawerItemCount(kind,attention,actions.unread);
      if(kind==='account'||kind==='notifications')
        return <AccountActions key={kind} {...actions} unread={count} only={kind}/>;
      return <DrawerItem key={kind} kind={kind} open={links[kind]} disabled={kind==='store'&&!actions.ready}
        selected={selected===kind||(kind==='streak'&&selected==='leaderboard')||(kind==='build'&&selected==='feedback')} count={count}/>;
    })}
  </View>;
}
// Reserve room on either side of the centered wordmark for the longest
// localized return label, keeping navigation outside the entire press target.
const centerHalfWidth=184;
const s=StyleSheet.create({
  toolbar:{flex:1,minWidth:0,height:44,alignSelf:'flex-start',flexDirection:'row',alignItems:'center'},
  wideToolbar:{position:'absolute',left:0,right:0,top:0,justifyContent:'flex-end'},
  toolbarCenter:{position:'absolute',left:'50%',marginLeft:-centerHalfWidth,width:2*centerHalfWidth,height:44,alignItems:'center',justifyContent:'center'},
  centerNavigation:{position:'absolute',right:'50%',marginRight:centerHalfWidth,top:0,flexDirection:'row'},
  centerBrand:{height:18,width:'100%',justifyContent:'center'},
  turnStatus:{fontSize:13,lineHeight:13,fontWeight:'600',color:colors.text,maxWidth:'100%',textAlign:'center'},
  brandReturn:{position:'absolute',right:0,maxWidth:centerHalfWidth-54,fontSize:12,color:colors.text,textDecorationLine:'underline'},
  brand:{height:44,flexDirection:'row',alignItems:'center',gap:5,paddingHorizontal:4,flexShrink:1},
  description:{position:'absolute',width:1,height:1,overflow:'hidden',opacity:0},
  wordmark:{color:colors.text,fontSize:17,letterSpacing:-.6,fontWeight:'800',flexShrink:1},
  iconButton:{width:40,height:44,alignItems:'center',justifyContent:'center'},
  tightButton:{width:36},disabled:{opacity:.35},
  row:{minHeight:44,paddingHorizontal:14,gap:12,borderRadius:8,flexDirection:'row',alignItems:'center'},
  icon:{width:26,height:26,alignItems:'center',justifyContent:'center'},
  avatar:{width:26,height:26,borderRadius:13},
  text:{fontSize:15,fontWeight:'600',color:colors.text},selected:{backgroundColor:'#26321c'},pressed:{backgroundColor:colors.raised},
});
