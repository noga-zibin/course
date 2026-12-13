import {PresenceDot} from './Presence';
import React,{useId,useState} from 'react';
import {Image,Platform,Pressable,StyleSheet,Text,View} from 'react-native';
import type {Account} from '../core/types';
import {recordDiagnosticEvent} from '../core/diagnostics';
import {copyText,t} from '../platform/i18n';
import {colors} from './components';

import {BugGlyph} from './BugGlyph';
import {NavigationGlyph} from './NavigationGlyph';

const unreadBellColor = '#ff6868';

type Actions={account:Account|null;baseUrl:string;unread:number;ready:boolean;onAccount:()=>void;onNotifications:()=>void;onStore:()=>void};
function AccountActions({account,baseUrl,unread,ready,onAccount,onNotifications,onStore,compact=false}:{compact?:boolean}&Actions){
  const description=useId();
  const [failed,setFailed]=useState('');
  let picture='';
  try{if(account?.picture_url)picture=new URL(account.picture_url,baseUrl).href;}catch{}
  const kinds=compact?(['notifications','account'] as const):(['notifications','store','account'] as const);
  return <>{kinds.map(kind=>{
    const bell=kind==='notifications',store=kind==='store',label=bell?copyText('Notifications'):store?t('ui.nav.store',{},'Store'):copyText(account?'Account menu':'Log in');
    const hint=bell?(unread?copyText('Unread notifications: {v0}',{v0:unread}):undefined):store?undefined:account?.display_name;
    return <Pressable key={kind} testID={`${compact?'toolbar':'header'}-${kind}`} accessibilityRole="button" accessibilityLabel={label} accessibilityHint={hint}
      {...(Platform.OS==='web'&&hint?{'aria-describedby':description+kind}:{})} disabled={!ready} onPress={bell&&account?onNotifications:store?onStore:onAccount}
      style={({pressed})=>[compact?s.iconButton:s.row,pressed&&s.pressed]}>
      <View style={s.icon}>{!bell&&!store&&picture&&failed!==picture?<Image source={{uri:picture}} onError={()=>setFailed(picture)} accessible={false} style={s.avatar}/>:<NavigationGlyph kind={kind} color={bell && unread > 0 ? unreadBellColor : undefined}/>}
        {kind==='account'&&<PresenceDot id={account?.canonical_user_id||account?.id} overlay/>}{bell&&unread>0&&<Text accessible={false} style={s.badge}>{unread>99?'99+':unread}</Text>}</View>
      {!compact&&<Text style={s.text}>{label}</Text>}
      {Platform.OS==='web'&&hint&&<Text nativeID={description+kind} style={s.description}>{hint}</Text>}
    </Pressable>;
  })}</>;
}
export function ToolbarLinks({onMatchChat,onGames,short,centered,turnStatus,clock,...actions}:Actions&{
  onMatchChat?:()=>void;onGames:()=>void;short:boolean;centered:boolean;turnStatus?:string;clock?:React.ReactNode;
}){
  const markSize=centered?18:28;
  const brand=<Pressable accessibilityRole="button" accessibilityLabel="BuildPlay" accessibilityHint={copyText('Back to games')}
    testID="toolbar-brand" onPress={onGames} style={({pressed})=>[s.brand,centered&&s.centerBrand,pressed&&s.pressed]}>
    <Image accessible={false} source={require('../../assets/home-mark.png')} style={{width:markSize,height:markSize}}/>{!short&&<Text numberOfLines={1} style={s.wordmark}>BuildPlay</Text>}
    {centered&&<Text numberOfLines={1} style={s.brandReturn}>{copyText('Back to games')}</Text>}
  </Pressable>;
  return <View pointerEvents="box-none" style={[s.toolbar,centered&&s.wideToolbar]}>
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
    <AccountActions {...actions} compact/>
  </View>;
}
type Destination='games'|'matches'|'chats'|'calls'|'store'|'daily-seed'|'streak'|'leaderboard'|'record'|'build'|'feedback';
export function PortalDrawerItems({gamesLabel,matchesLabel,onGames,onMatches,onChats,onCalls,onDailySeed,onStreak,onLeaderboard,onRecord,onBuild,onFeedback,selected,...actions}:Actions&{
  gamesLabel:string;matchesLabel:string;onGames:()=>void;onMatches:()=>void;onChats:()=>void;onCalls:()=>void;onDailySeed:()=>void;onStreak:()=>void;onLeaderboard:()=>void;onRecord:()=>void;onBuild:()=>void;onFeedback:()=>void;selected:Destination;
}){
  const links:[Exclude<Destination,'build'|'feedback'>,string,()=>void][]=[['chats',copyText('Chats'),onChats],['calls',copyText('Calls'),onCalls],['games',gamesLabel,onGames],['matches',matchesLabel,onMatches],['daily-seed',copyText('Daily Seed'),onDailySeed],['streak',copyText('Streak'),onStreak],['leaderboard',copyText('Leaderboard'),onLeaderboard],['record',copyText('My record'),onRecord]];
  return <View testID="drawer-items" style={{gap:5}}>{links.map(([kind,label,open])=><Pressable key={kind} testID={`header-${kind}`} accessibilityRole="button" accessibilityLabel={label} accessibilityState={{selected:selected===kind}}
    {...(Platform.OS==='web'&&selected===kind?{'aria-current':'page' as const}:{})} onPress={()=>{recordDiagnosticEvent('press',{label});open();}}
    style={({pressed})=>[s.row,selected===kind&&s.selected,pressed&&s.pressed]}>
    <View style={s.icon}><NavigationGlyph kind={kind} color={selected===kind?colors.accent:colors.text}/></View>
    <Text style={[s.text,selected===kind&&{color:colors.accent}]}>{label}</Text>
  </Pressable>)}<AccountActions {...actions}/>
    <Pressable testID="header-build" accessibilityRole="button" accessibilityState={{selected:selected==='build'}}
      {...(Platform.OS==='web'&&selected==='build'?{'aria-current':'page' as const}:{})}
      onPress={onBuild} style={[s.row,selected==='build'&&s.selected]}>
      <View style={s.icon}><NavigationGlyph kind="build" color={selected==='build'?colors.accent:colors.text}/></View>
      <Text style={[s.text,selected==='build'&&{color:colors.accent}]}>{copyText('Build')}</Text>
    </Pressable>
    <Pressable testID="header-feedback" accessibilityRole="button" accessibilityState={{selected:selected==='feedback'}}
      onPress={onFeedback} style={[s.row,selected==='feedback'&&s.selected]}>
      <View style={s.icon}><BugGlyph/></View><Text style={s.text}>{copyText('Feedback')}</Text>
    </Pressable></View>;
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
  badge:{position:'absolute',right:-6,top:-5,paddingHorizontal:3,borderRadius:8,backgroundColor:unreadBellColor,color:colors.ink,fontSize:9,lineHeight:14,fontWeight:'800'},
  text:{fontSize:15,fontWeight:'600',color:colors.text},selected:{backgroundColor:'#26321c'},pressed:{backgroundColor:colors.raised},
});
