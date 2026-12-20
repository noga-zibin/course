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
import {DOCKED_REPORT_BUTTON_WIDTH} from './bugPosition';

const drawerRowGap=5;

type Actions={account:Account|null;baseUrl:string;unread:number;ready:boolean;onAccount:()=>void;onNotifications:()=>void;onStore:()=>void};
function AccountActions({account,baseUrl,unread,ready,onAccount,onNotifications,onStore,compact=false,tight=false,only}:{compact?:boolean;tight?:boolean;only?:'notifications'|'account'|'store'}&Actions){
  const description=useId();
  const [failed,setFailed]=useState('');
  let picture='';
  try{if(account?.picture_url)picture=new URL(account.picture_url,baseUrl).href;}catch{}
  const kinds=only?[only]:compact?(['notifications','account'] as const):(['notifications','store','account'] as const);
  return <>{kinds.map(kind=>{
    const bell=kind==='notifications',store=kind==='store',label=kind==='account'?pageLabels.account(!!account):pageLabels[kind]();
    const hint=bell?(unread?copyText('Unread notifications: {v0}',{v0:unread}):undefined):store?undefined:account?.display_name;
    return <Pressable key={kind} testID={`${compact?'toolbar':'header'}-${kind}`} accessibilityRole="button" accessibilityLabel={label} accessibilityHint={hint}
      {...(Platform.OS==='web'&&hint?{'aria-describedby':description+kind}:{})} disabled={!ready} onPress={bell&&account?onNotifications:store?onStore:onAccount}
      style={({pressed})=>[compact?s.iconButton:s.row,tight&&s.tightButton,pressed&&s.pressed]}>
      <View style={s.icon}>{!bell&&!store&&picture&&failed!==picture?<Image source={{uri:picture}} onError={()=>setFailed(picture)} accessible={false} style={s.avatar}/>:<NavigationGlyph kind={kind} color={bell && unread > 0 ? badgeColor : undefined}/>}
        {kind==='account'&&<PresenceDot id={account?.canonical_user_id||account?.id} overlay/>}{bell&&<CountBadge count={unread}/>}</View>
      {!compact&&<Text style={s.text}>{label}</Text>}
      {Platform.OS==='web'&&hint&&<Text nativeID={description+kind} style={s.description}>{hint}</Text>}
    </Pressable>;
  })}</>;
}
export function ToolbarLinks({onAgent,onMatchChat,onGames,onBack,canGoBack,centered,turnStatus,clock,reportControls,...actions}:Actions&{
  onAgent?:()=>void;onMatchChat?:()=>void;onGames:()=>void;onBack:()=>void;canGoBack:boolean;centered:boolean;turnStatus?:string;clock?:React.ReactNode;reportControls:React.ReactNode;
}){
  const {width}=useWindowDimensions(),insets=useSafeAreaInsets();
  const safeWidth=width-insets.left-insets.right;
  const short=safeWidth<(onMatchChat?480:390)||Boolean(onMatchChat&&safeWidth>=640&&safeWidth<760);
  const tight=safeWidth<(onAgent?380:336);
  const tiny=!!onAgent&&!!onMatchChat&&safeWidth<360;
  const buttonWidth=tiny?28:tight?s.tightButton.width:s.iconButton.width;
  const markSize=centered?18:tiny?18:28;
  const backLabel=pageLabels.back();
  const backDisabled=!actions.ready||!canGoBack;
  const back=<Pressable testID="toolbar-back" accessibilityRole="button" accessibilityLabel={backLabel} disabled={backDisabled}
    onPress={onBack} style={({pressed})=>[s.iconButton,tight&&s.tightButton,tiny&&{width:28},centered&&s.centerBack,pressed&&s.pressed,backDisabled&&s.disabled]}>
    <NavigationGlyph kind="back"/>
  </Pressable>;
  const brand=<Pressable accessibilityRole="button" accessibilityLabel="BuildPlay" accessibilityHint={copyText('Back to games')}
    testID="toolbar-brand" onPress={onGames} style={({pressed})=>[s.brand,centered&&s.centerBrand,pressed&&s.pressed]}>
    <Image accessible={false} source={require('../../assets/home-mark.png')} style={{width:markSize,height:markSize}}/>{!short&&<Text numberOfLines={1} style={s.wordmark}>BuildPlay</Text>}
    {centered&&<Text numberOfLines={1} style={s.brandReturn}>{copyText('Back to games')}</Text>}
  </Pressable>;
  const agent=onAgent&&<Pressable testID="toolbar-agent" accessibilityRole="button" accessibilityLabel={copyText('Personal agent')}
    style={({pressed})=>[s.iconButton,tight&&s.tightButton,tiny&&{width:28},pressed&&s.pressed]} onPress={onAgent}><AgentMark/></Pressable>;
  const actionWidth=(onAgent?buttonWidth:0)+(tiny?16:0)+(onMatchChat?4*buttonWidth+2*DOCKED_REPORT_BUTTON_WIDTH:3*buttonWidth+DOCKED_REPORT_BUTTON_WIDTH);
  return <View pointerEvents="box-none" style={[s.toolbar,centered?s.wideToolbar:{minWidth:actionWidth+markSize+2*s.brand.paddingHorizontal}]}>
    {centered?<View pointerEvents="box-none" style={s.toolbarCenter}>
      {brand}
      {back}
      {turnStatus&&(Platform.OS==='web'
        ? <span data-testid="history-status" aria-live="polite" title={turnStatus} dir="auto"
            style={{...s.turnStatus,lineHeight:'13px',display:'-webkit-box',WebkitLineClamp:2,WebkitBoxOrient:'vertical',overflow:'hidden',overflowWrap:'anywhere'}}>{turnStatus}</span>
        : <Text testID="history-status" accessibilityLiveRegion="polite" numberOfLines={2} style={s.turnStatus}>{turnStatus}</Text>)}
    </View>:<>{back}{brand}{agent}</>}
    {centered?clock:<View style={{flex:1}}/>}
    {centered&&agent}
    {onMatchChat&&<Pressable testID="toolbar-match-chat" accessibilityRole="button" accessibilityLabel={copyText('Chats')}
      style={[s.iconButton,tight&&s.tightButton,tiny&&{width:28}]} onPress={onMatchChat}><NavigationGlyph kind="chats"/></Pressable>}
    {reportControls}
    <AccountActions {...actions} compact tight={tight}/>
  </View>;
}
type Destination='games'|'matches'|'chats'|'calls'|'store'|'daily-seed'|'streak'|'leaderboard'|'record'|'build'|'feedback'|'approvals'|'analytics';

function DrawerItem({kind,open,selected,count=0}:{
  kind:Exclude<Destination,'feedback'>;open:()=>void;selected:boolean;count?:number;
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
    accessibilityState={{selected}} accessibilityHint={hint}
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
    'daily-seed':onDailySeed, streak:onStreak, leaderboard:onLeaderboard, record:onRecord, build:onBuild,
  } as const;
  return <View testID="drawer-items" style={{gap:drawerRowGap}}>
    {menu.map(kind=>{
      const count=drawerItemCount(kind,attention,actions.unread);
      if(kind==='store'||kind==='account'||kind==='notifications')
        return <AccountActions key={kind} {...actions} unread={count} only={kind}/>;
      return <DrawerItem key={kind} kind={kind} open={links[kind]}
        selected={selected===kind||(kind==='build'&&selected==='feedback')} count={count}/>;
    })}
  </View>;
}
const s=StyleSheet.create({
  toolbar:{flex:1,minWidth:0,height:44,alignSelf:'flex-start',flexDirection:'row',alignItems:'center'},
  wideToolbar:{position:'absolute',left:0,right:0,top:0,justifyContent:'flex-end'},
  toolbarCenter:{position:'absolute',left:'50%',marginLeft:-170,width:340,height:44,alignItems:'center',justifyContent:'center'},
  centerBack:{position:'absolute',left:112,top:0},
  centerBrand:{height:18,width:'100%',justifyContent:'center'},
  turnStatus:{fontSize:13,lineHeight:13,fontWeight:'600',color:colors.text,maxWidth:'100%',textAlign:'center'},
  brandReturn:{position:'absolute',right:0,maxWidth:102,fontSize:12,color:colors.text,textDecorationLine:'underline'},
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
