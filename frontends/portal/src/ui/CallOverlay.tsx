import {usePlayerProfiles} from './usePlayerProfiles';
import {CHAT_BAR_HEIGHT,CHAT_INBOX_WIDTH} from './ChatViewport';
import {PlayerIdentity} from './PlayerIdentity';
import React,{useEffect,useRef,useState} from 'react';
import {Animated,PanResponder,View,useWindowDimensions} from 'react-native';
import {Video} from '../platform/call-media';
import {ApiError,PortalApi} from '../core/api';
import {recordDiagnosticEvent} from '../core/diagnostics';
import {useApp} from './context';
import {Button,Copy,Title,Row,colors} from './components';
import {copyText,getDirection} from '../platform/i18n';

export type Call = {room:string;id:string;video:boolean;members:Record<string,string>};
export type CallOverlayProps = {call:Call; splitChat?:boolean; headerClearance:number; readyToPlay:boolean; onParticipants:(count:number)=>void;
  hangup:(invitationEnded?:boolean)=>void;play:()=>void;onControlsHeight:(height:number)=>void};
function Tile({stream,label,local,index,headerClearance,splitChat,video,profile}:{
  stream:any;label:string;local:boolean;index:number;headerClearance:number;splitChat:boolean;video:boolean;
  profile:React.ComponentProps<typeof PlayerIdentity>['profile'];
}) {
  const {width,height}=useWindowDimensions();
  const pos=useRef(new Animated.ValueXY()).current;
  const origin=useRef({x:0,y:0});
  // Dock on the conversation side below its controls, clear of the inbox.
  const columns=Math.max(1,Math.floor((width-(splitChat?CHAT_INBOX_WIDTH:0))/116));
  const offset=(index%columns)*116+4;
  const startX=splitChat&&getDirection()==='ltr'?width-110-offset:offset;
  const startY=Math.max(76,headerClearance+(splitChat?CHAT_BAR_HEIGHT+8:4))+Math.floor(index/columns)*100;
  // A drag offset from the opposite dock can put a tile outside the window.
  React.useLayoutEffect(()=>{
    origin.current={x:0,y:0};
    pos.setValue(origin.current);
  },[pos,startX,startY,width,height]);
  const drag=React.useMemo(()=>PanResponder.create({
    onStartShouldSetPanResponder:()=>true,
    onPanResponderMove:(_,g)=>pos.setValue({x:origin.current.x+g.dx,y:origin.current.y+g.dy}),
    onPanResponderRelease:(_,g)=>{
      origin.current={x:Math.max(-startX,Math.min(width-112-startX,origin.current.x+g.dx)),
        y:Math.max(-startY,Math.min(height-100-startY,origin.current.y+g.dy))};pos.setValue(origin.current);
    },
  }),[width,height,startX,startY,pos]);
  return <Animated.View testID="call-tile" {...drag.panHandlers} style={{position:'absolute',left:startX,top:startY,width:110,height:94,
    borderRadius:14,overflow:'hidden',backgroundColor:colors.raised,transform:pos.getTranslateTransform()}}>
    <View pointerEvents="none" style={video?{flex:1}:{position:'absolute',width:1,height:1,opacity:0}}>
      <Video stream={stream} local={local}/>
    </View>
    {video?<Copy small numberOfLines={1}>{label}</Copy>:
      <PlayerIdentity profile={profile} label={label} stacked singleLine size={32} profilePress={false}
        style={{flex:1,justifyContent:'center',paddingHorizontal:4,gap:6}}/>}
  </Animated.View>;
}

export function CallOverlay({call,splitChat=false,headerClearance,readyToPlay,onParticipants,hangup,play,onControlsHeight}:CallOverlayProps) {
  const {p,notify}=useApp();
  const me=p.account?.canonical_user_id||p.account!.id;
  const profileFor=usePlayerProfiles(Object.keys(call.members),true);
  const [minimized,setMinimized]=useState(false);
  const [streams,setStreams]=useState<Record<string,any>>({});
  const [status,setStatus]=useState<'waiting'|'connecting'|'connected'|'stalled'>('connecting');
  const [muted,setMuted]=useState(false),[camera,setCamera]=useState(call.video);
  const finish=useRef(hangup);finish.current=hangup;
  const alert=useRef(notify);alert.current=notify;
  const participants=useRef(onParticipants);participants.current=onParticipants;
  const session=useRef<{close:()=>void;mute:(v:boolean)=>void;camera:(v:boolean)=>void}|null>(null);
  useEffect(()=>{
    const path=`/messenger/rooms/${call.room}/calls/${call.id}`,api=new PortalApi(p.baseUrl),account=p.account;
    const engine=require('../../../../static/shared/call-engine.js');
    let invitationEnded=false;
    let active=true;
    const live=engine.start({me,video:call.video,changed:setStreams,onConnectionStatus:setStatus,ended:(message:string,reason?:string)=>{
      if(reason)recordDiagnosticEvent('call_media_failed',{reason,video:call.video});
      alert.current(reason?copyText(message):message);
      finish.current(invitationEnded);
    },request:async(method:string,suffix:string,body?:unknown)=>{
      try{
        const result=await api.request(method,path+suffix,body,account);
        if(active&&(method==='GET'||suffix==='/join'))participants.current(result.peers.length);
        return result;
      }catch(error){
        if(method==='POST'&&suffix==='/join'&&error instanceof ApiError&&error.status===410)invitationEnded=true;
        throw error;
      }
    }});
    session.current=live;
    return ()=>{active=false;live.close();session.current=null;};
  },[call.id,me,p.baseUrl,p.account?.id]);
  const entries=Object.entries(streams);
  const label=status==='waiting'?copyText('Waiting for others to join…')
    :status==='connected'?copyText(call.video?'Video call':'Audio call')
    :status==='stalled'?copyText('Still trying to connect. Check your network or end the call and try again.')
    :copyText('Connecting…');
  const compact=minimized||!!p.selectedMatch;
  const title=Object.entries(call.members).filter(([id])=>id!==me).map(([,n])=>n).join(', ');

  return <View pointerEvents={compact?'box-none':'auto'} style={{position:'absolute',top:0,bottom:0,left:0,right:0,zIndex:5,
    ...(compact?{}:{backgroundColor:colors.background,padding:18,paddingTop:64})}}>
    {!compact&&<><Title>{title}</Title><Copy testID="expanded-call-status" muted={status!=='stalled'}>{label}</Copy>
      <View style={{flex:1,flexDirection:'row',flexWrap:'wrap',alignContent:'center',justifyContent:'center',gap:10,paddingBottom:64}}>
      {entries.map(([id,stream])=><View key={id} style={{width:entries.length===1?'94%':'46%',height:entries.length>4?'25%':'40%',
        minHeight:84,backgroundColor:colors.raised,borderRadius:18,overflow:'hidden'}}>
        {call.video?<View style={{flex:1}}><Video stream={stream} local={id===me}/></View>:
          <View style={{position:'absolute',width:1,height:1,opacity:0}}><Video stream={stream} local={id===me}/></View>}
        <PlayerIdentity profile={profileFor(id)} presence={id} singleLine
          label={id===me?'You':profileFor(id)?.display_name||call.members[id]||''}
          size={call.video?28:40} style={{padding:6,...(!call.video&&{flex:1})}}/>
      </View>)}
      </View></>}

    {compact&&entries.map(([id,stream],i)=><Tile key={id} splitChat={splitChat} video={call.video} profile={profileFor(id)} stream={stream} local={id===me} label={id===me?'You':call.members[id]||'Participant'} index={i} headerClearance={headerClearance}/>)}
    <View testID="call-controls" onLayout={({nativeEvent:{layout}})=>onControlsHeight(layout.height+8)}
      style={{position:'absolute',bottom:8,alignSelf:'center',maxWidth:'100%',padding:6,borderRadius:14,backgroundColor:colors.surface}}>
      {compact&&status==='stalled'&&<Copy>{label}</Copy>}
      <Row style={{justifyContent:'center'}}>
        <Button compact danger onPress={()=>hangup()}>{copyText('End call')}</Button>
        <Button compact secondary onPress={()=>{session.current?.mute(!muted);setMuted(!muted);}}>{muted?'Unmute':'Mute'}</Button>
        {call.video&&<Button compact secondary onPress={()=>{session.current?.camera(!camera);setCamera(!camera);}}>{camera?'Camera off':'Camera on'}</Button>}
        <Button compact secondary disabled={!readyToPlay} onPress={()=>{setMinimized(true);play();}}>{copyText('Play a game')}</Button>
        {!p.selectedMatch&&<Button compact secondary onPress={()=>setMinimized(!minimized)}>{compact?'Expand':'Minimize'}</Button>}
      </Row>
    </View>
  </View>;
}
