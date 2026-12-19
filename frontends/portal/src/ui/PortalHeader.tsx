import {drawerItems,type DrawerItemId} from '../core/presentation';
import {PresenceDot} from './Presence';
import React,{useId,useState} from 'react';
import {Image,Platform,Pressable,StyleSheet,Text,View} from 'react-native';
import type {Account,AttentionCounts} from '../core/types';
import {recordDiagnosticEvent} from '../core/diagnostics';
import {copyText,t,unreadMessageLabel} from '../platform/i18n';
import {colors} from './components';

import {NavigationGlyph} from './NavigationGlyph';
import {DOCKED_REPORT_BUTTON_WIDTH} from './bugPosition';

const badgeColor = '#ff6868';
const drawerRowGap=5;

function CountBadge({count}:{count:number}){
  if (count <= 0) return null;
  return <Text accessible={false} aria-hidden style={s.badge}>{count>99?'99+':count}</Text>;
}

type Actions={account:Account|null;baseUrl:string;unread:number;ready:boolean;onAccount:()=>void;onNotifications:()=>void;onStore:()=>void};
function AccountActions({account,baseUrl,unread,ready,onAccount,onNotifications,onStore,compact=false,only}:{compact?:boolean;only?:'notifications'|'account'|'store'}&Actions){
  const description=useId();
  const [failed,setFailed]=useState('');
  let picture='';
  try{if(account?.picture_url)picture=new URL(account.picture_url,baseUrl).href;}catch{}
  const kinds=only?[only]:compact?(['notifications','account'] as const):(['notifications','store','account'] as const);
  return <>{kinds.map(kind=>{
    const bell=kind==='notifications',store=kind==='store',label=bell?copyText('Notifications'):store?t('ui.nav.store',{},'Store'):copyText(account?'Account menu':'Log in');
    const hint=bell?(unread?copyText('Unread notifications: {v0}',{v0:unread}):undefined):store?undefined:account?.display_name;
    return <Pressable key={kind} testID={`${compact?'toolbar':'header'}-${kind}`} accessibilityRole="button" accessibilityLabel={label} accessibilityHint={hint}
      {...(Platform.OS==='web'&&hint?{'aria-describedby':description+kind}:{})} disabled={!ready} onPress={bell&&account?onNotifications:store?onStore:onAccount}
      style={({pressed})=>[compact?s.iconButton:s.row,pressed&&s.pressed]}>
      <View style={s.icon}>{!bell&&!store&&picture&&failed!==picture?<Image source={{uri:picture}} onError={()=>setFailed(picture)} accessible={false} style={s.avatar}/>:<NavigationGlyph kind={kind} color={bell && unread > 0 ? badgeColor : undefined}/>}
        {kind==='account'&&<PresenceDot id={account?.canonical_user_id||account?.id} overlay/>}{bell&&<CountBadge count={unread}/>}</View>
      {!compact&&<Text style={s.text}>{label}</Text>}
      {Platform.OS==='web'&&hint&&<Text nativeID={description+kind} style={s.description}>{hint}</Text>}
    </Pressable>;
  })}</>;
}
export function ToolbarLinks({onMatchChat,onGames,short,centered,turnStatus,clock,reportControls,...actions}:Actions&{
  onMatchChat?:()=>void;onGames:()=>void;short:boolean;centered:boolean;turnStatus?:string;clock?:React.ReactNode;reportControls:React.ReactNode;
}){
  const markSize=centered?18:28;
  const brand=<Pressable accessibilityRole="button" accessibilityLabel="BuildPlay" accessibilityHint={copyText('Back to games')}
    testID="toolbar-brand" onPress={onGames} style={({pressed})=>[s.brand,centered&&s.centerBrand,pressed&&s.pressed]}>
    <Image accessible={false} source={require('../../assets/home-mark.png')} style={{width:markSize,height:markSize}}/>{!short&&<Text numberOfLines={1} style={s.wordmark}>BuildPlay</Text>}
    {centered&&<Text numberOfLines={1} style={s.brandReturn}>{copyText('Back to games')}</Text>}
  </Pressable>;
  const actionWidth=onMatchChat?3*s.iconButton.width+2*DOCKED_REPORT_BUTTON_WIDTH:2*s.iconButton.width+DOCKED_REPORT_BUTTON_WIDTH;
  return <View pointerEvents="box-none" style={[s.toolbar,centered?s.wideToolbar:{minWidth:actionWidth+markSize+2*s.brand.paddingHorizontal}]}>
    {centered?<View pointerEvents="box-none" style={s.toolbarCenter}>
      {brand}
      {turnStatus&&(Platform.OS==='web'
        ? <span data-testid="history-status" aria-live="polite" title={turnStatus} dir="auto"
            style={{...s.turnStatus,lineHeight:'13px',display:'-webkit-box',WebkitLineClamp:2,WebkitBoxOrient:'vertical',overflow:'hidden',overflowWrap:'anywhere'}}>{turnStatus}</span>
        : <Text testID="history-status" accessibilityLiveRegion="polite" numberOfLines={2} style={s.turnStatus}>{turnStatus}</Text>)}
    </View>:brand}
    {centered?clock:<View style={{flex:1}}/>}
    {onMatchChat&&<Pressable testID="toolbar-match-chat" accessibilityRole="button" accessibilityLabel={copyText('Chats')}
      style={s.iconButton} onPress={onMatchChat}><NavigationGlyph kind="chats"/></Pressable>}
    {reportControls}
    <AccountActions {...actions} compact/>
  </View>;
}
type Destination='games'|'matches'|'chats'|'calls'|'store'|'daily-seed'|'streak'|'leaderboard'|'record'|'build'|'feedback'|'approvals'|'analytics';

function DrawerItem({kind,label,open,selected,count=0}:{
  kind:Exclude<Destination,'feedback'>;label:string;open:()=>void;selected:boolean;count?:number;
}){
  const description=useId();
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
    <DrawerItem kind="approvals" label={copyText('Approvals')} count={approvals}
      selected={selected==='approvals'} open={onApprovals}/>
    <DrawerItem kind="analytics" label={copyText('Analytics')}
      selected={selected==='analytics'} open={onAnalytics}/>
  </View>;
}

export function PortalDrawerItems({menu=drawerItems,gamesLabel,matchesLabel,onGames,onMatches,onChats,onCalls,onDailySeed,onStreak,onLeaderboard,onRecord,onBuild,selected,attention,...actions}:Actions&{
  menu?:readonly DrawerItemId[];gamesLabel:string;matchesLabel:string;onGames:()=>void;onMatches:()=>void;onChats:()=>void;onCalls:()=>void;onDailySeed:()=>void;onStreak:()=>void;onLeaderboard:()=>void;onRecord:()=>void;onBuild:()=>void;selected:Destination;attention:AttentionCounts|null;
}){
  const links = {
    chats:[copyText('Chats'),onChats], calls:[copyText('Calls'),onCalls],
    games:[gamesLabel,onGames], matches:[matchesLabel,onMatches],
    'daily-seed':[copyText('Daily Seed'),onDailySeed], streak:[copyText('Streak'),onStreak],
    leaderboard:[copyText('Leaderboard'),onLeaderboard], record:[copyText('My record'),onRecord],
    build:[copyText('Build'),onBuild],
  } as const;
  return <View testID="drawer-items" style={{gap:drawerRowGap}}>
    {menu.map(kind=>{
      if(kind==='store'||kind==='account'||kind==='notifications')
        return <AccountActions key={kind} {...actions} only={kind}/>;
      const [label,open]=links[kind];
      const count=kind==='build'?attention?.feedback:
        kind==='matches'||kind==='chats'||kind==='calls'||kind==='streak'?attention?.[kind]:undefined;
      return <DrawerItem key={kind} kind={kind} label={label} open={open}
        selected={selected===kind||(kind==='build'&&selected==='feedback')} count={count}/>;
    })}
  </View>;
}
const s=StyleSheet.create({
  toolbar:{flex:1,minWidth:0,height:44,alignSelf:'flex-start',flexDirection:'row',alignItems:'center'},
  wideToolbar:{position:'absolute',left:0,right:0,top:0,justifyContent:'flex-end'},
  toolbarCenter:{position:'absolute',left:'50%',marginLeft:-170,width:340,height:44,alignItems:'center',justifyContent:'center'},
  centerBrand:{height:18,width:'100%',justifyContent:'center'},
  turnStatus:{fontSize:13,lineHeight:13,fontWeight:'600',color:colors.text,maxWidth:'100%',textAlign:'center'},
  brandReturn:{position:'absolute',right:0,maxWidth:102,fontSize:12,color:colors.text,textDecorationLine:'underline'},
  brand:{height:44,flexDirection:'row',alignItems:'center',gap:5,paddingHorizontal:4,flexShrink:1},
  description:{position:'absolute',width:1,height:1,overflow:'hidden',opacity:0},
  wordmark:{color:colors.text,fontSize:17,letterSpacing:-.6,fontWeight:'800',flexShrink:1},
  iconButton:{width:40,height:44,alignItems:'center',justifyContent:'center'},
  row:{minHeight:44,paddingHorizontal:14,gap:12,borderRadius:8,flexDirection:'row',alignItems:'center'},
  icon:{width:26,height:26,alignItems:'center',justifyContent:'center'},
  avatar:{width:26,height:26,borderRadius:13},
  badge:{position:'absolute',right:-6,top:-5,paddingHorizontal:3,borderRadius:8,backgroundColor:badgeColor,color:colors.ink,fontSize:9,lineHeight:14,fontWeight:'800'},
  text:{fontSize:15,fontWeight:'600',color:colors.text},selected:{backgroundColor:'#26321c'},pressed:{backgroundColor:colors.raised},
});
