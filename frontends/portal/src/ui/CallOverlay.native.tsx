import {CallIdentity} from './CallIdentity';
import {usePlayerProfiles} from './usePlayerProfiles';
import {CHAT_BAR_HEIGHT,CHAT_INBOX_WIDTH} from './ChatViewport';
import React,{useEffect,useRef,useState} from 'react';
import {PanResponder,PermissionsAndroid,Platform,View,useWindowDimensions} from 'react-native';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {matchDockSize} from './bugPosition';
import {WebView} from 'react-native-webview';
import {ApiError,PortalApi} from '../core/api';
import {useApp} from './context';
import {Button,Copy,Row,Title,colors} from './components';
import type {CallOverlayProps} from './CallOverlay';
import {getDirection,copyText} from '../platform/i18n';

type Point={x:number;y:number};
function DragTarget({label,point,move,children}:{label:string;point:Point;move:(p:Point)=>void;children:React.ReactNode}){
  const live=useRef({point,move});live.current={point,move};
  const responder=React.useMemo(()=>{
    let start:Point;
    return PanResponder.create({onStartShouldSetPanResponder:()=>true,
      onPanResponderGrant:()=>{start=live.current.point;},
      onPanResponderMove:(_,g)=>live.current.move({x:start.x+g.dx,y:start.y+g.dy})});
  },[]);
  return <View accessibilityLabel={label} {...responder.panHandlers}
    style={{position:'absolute',left:point.x,top:point.y,width:110,height:94,borderRadius:14,overflow:'hidden',justifyContent:'flex-end'}}>
    {children}
  </View>;
}

export function CallOverlay({call,splitChat=false,headerClearance,readyToPlay,onParticipants,hangup,play,onControlsHeight}:CallOverlayProps){
  const {p,notify}=useApp(),account=p.account!,me=account.canonical_user_id||account.id;
  const profileFor=usePlayerProfiles(Object.keys(call.members),true);
  const name=(id:string)=>id===me?'You':profileFor(id)?.display_name||call.members[id]||'Participant';
  const browser=useRef<WebView<object>>(null),disposed=useRef(false),started=useRef(false);
  const invitationEnded=useRef(false);
  const path=`/messenger/rooms/${call.room}/calls/${call.id}`;
  const api=React.useMemo(()=>new PortalApi(p.baseUrl),[p.baseUrl]);
  const url=p.baseUrl+'/static/call-media.html';
  const [ids,setIds]=useState<string[]>([]),[minimized,setMinimized]=useState(false);
  const [muted,setMuted]=useState(false),[camera,setCamera]=useState(call.video);
  const mediaChoices=useRef({muted:false,cameraEnabled:call.video});
  const [area,setArea]=useState({width:1,height:1}),[offsets,setOffsets]=useState<Record<string,Point>>({});
  const insets=useSafeAreaInsets(),{width}=useWindowDimensions();
  const top=insets.top+matchDockSize(width,insets,!!p.selectedMatch).height+8;
  const [controls,setControls]=useState(0);
  const compact=minimized||!!p.selectedMatch;
  // Both the native label and the media document use these same bounds.
  // The WebView handles media only and never needs the profile artwork.
  const rtl=getDirection()==='rtl';
  const positions=React.useMemo(()=>{
    const result:Record<string,Point&{width:number;height:number}>={};
    const cols=Math.max(1,Math.floor((area.width-(splitChat?CHAT_INBOX_WIDTH:0))/116));
    const startY=Math.max(4,headerClearance-top+(splitChat?CHAT_BAR_HEIGHT+8:4));
    const rows=Math.ceil(ids.length/2);
    const available=Math.max(0,area.height-controls-84);
    const width=Math.floor(Math.max(0,area.width-24)*(ids.length===1?0.94:0.46));
    const height=Math.floor(Math.min(available*.4,Math.max(0,(available-10*(rows-1))/Math.max(1,rows))));
    ids.forEach((id,i)=>{
      if(!compact){
        const lastAlone=i===ids.length-1&&i%2===0;
        result[id]={width,height,x:Math.round((area.width-width)/2+(lastAlone?0:(i%2-.5)*(width+10))),
          y:Math.round(80+(available-rows*height-10*(rows-1))/2+Math.floor(i/2)*(height+10))};
        return;
      }
      const x=4+(i%cols)*116;
      const pos=offsets[id]||{x:splitChat&&!rtl?area.width-110-x:x,y:startY+Math.floor(i/cols)*100};
      result[id]={width:110,height:94,x:Math.max(0,Math.min(area.width-110,pos.x)),
        y:Math.max(0,Math.min(area.height-controls-94,pos.y))};
    });
    return result;
  },[area,ids,offsets,controls,splitChat,headerClearance,top,compact,rtl]);
  function dispatch(value:object){
    browser.current?.injectJavaScript('window.buildPlayMedia?.('+JSON.stringify(value)+');true;');
  }
  useEffect(()=>{dispatch({type:'layout',compact,positions,nativeLabels:true});},[compact,positions]);
  useEffect(()=>{disposed.current=false;return()=>{
    disposed.current=true;
    void api.request('DELETE',path,undefined,account).catch(()=>{});
  };},[path,account.id,api]);
  async function receive(raw:string){
    if(disposed.current)return;
    const msg=JSON.parse(raw);
    if(msg.type==='ready'){
      if(started.current)return;
      started.current=true;
      if(Platform.OS==='android'){
        const list=[PermissionsAndroid.PERMISSIONS.RECORD_AUDIO,...(call.video?[PermissionsAndroid.PERMISSIONS.CAMERA]:[])];
        const grants=await PermissionsAndroid.requestMultiple(list);
        if(list.some(key=>grants[key]!=='granted'))throw Error('Allow microphone and camera access in Settings to join this call.');
      }
      if(!disposed.current)dispatch({type:'start',me,video:call.video,members:call.members,...mediaChoices.current});
    }else if(msg.type==='request'){
      // The media document can reach only this active call. Account credentials stay in native storage.
      const valid=msg.method==='GET'&&/^\?after=\d+$/.test(msg.suffix)
        ||msg.method==='POST'&&['','/join'].includes(msg.suffix)
        ||msg.method==='DELETE'&&msg.suffix==='';
      if(!valid||!Number.isSafeInteger(msg.id))return;
      try{
        const value=await api.request(msg.method,path+msg.suffix,msg.body,account);
        if(!disposed.current){
          if(msg.method==='GET'||msg.suffix==='/join')onParticipants(value.peers.length);
          dispatch({type:'result',id:msg.id,value});
        }
        else if(msg.suffix==='/join')void api.request('DELETE',path,undefined,account).catch(()=>{});
      }catch(error){
        if(msg.method==='POST'&&msg.suffix==='/join'&&error instanceof ApiError&&error.status===410)invitationEnded.current=true;
        if(!disposed.current)dispatch({type:'result',id:msg.id,error:error instanceof Error?error.message:'Call unavailable'});
      }
    }else if(msg.type==='streams'&&Array.isArray(msg.ids)){
      setIds(msg.ids.filter((id:string)=>Object.hasOwn(call.members,id)));
    }else if(msg.type==='ended'){notify(msg.error||'Call ended');hangup(invitationEnded.current);}
  }
  const leave=()=>{dispatch({type:'close'});hangup();};
  return <View pointerEvents={compact?'box-none':'auto'}
    onLayout={({nativeEvent:{layout}})=>setArea({width:layout.width,height:layout.height})}
    style={{position:'absolute',top,bottom:insets.bottom,left:insets.left,right:insets.right,zIndex:5,backgroundColor:compact?'transparent':colors.background}}>
    <View pointerEvents="none" style={{position:'absolute',top:0,bottom:0,left:0,right:0}}>
      <WebView<object> ref={browser} source={{uri:url}} originWhitelist={[p.baseUrl]} onShouldStartLoadWithRequest={r=>r.url===url}
        setSupportMultipleWindows={false} incognito allowsInlineMediaPlayback mediaPlaybackRequiresUserAction={false}
        mediaCapturePermissionGrantType="grantIfSameHostElseDeny" scrollEnabled={false} bounces={false}
        style={{backgroundColor:'transparent'}} containerStyle={{backgroundColor:'transparent'}}
        onHttpError={e=>{if(e.nativeEvent.url===url){notify('Could not load the call');leave();}}}
        onError={()=>{notify('Could not connect to the call');leave();}}
        onMessage={e=>{void receive(e.nativeEvent.data).catch(error=>{notify(error.message);leave();});}}/>
    </View>
    {!compact&&<View pointerEvents="none" style={{paddingHorizontal:18,paddingTop:4,maxHeight:'28%',overflow:'hidden'}}>
      <Title>{Object.keys(call.members).filter(id=>id!==me).map(name).join(', ')}</Title>
      <Copy muted>{ids.length>1?(call.video?'Video call':'Audio call'):ids.length?'Waiting for others to join…':'Connecting…'}</Copy>
    </View>}
    {ids.map(id=>{
      const frame=positions[id];
      const identity=<CallIdentity profile={profileFor(id)} presence={id} label={name(id)} compact={compact} video={call.video}/>;
      return compact?<DragTarget key={id} label={'Move '+(id===me?'your video':name(id))}
        point={frame} move={pos=>setOffsets(v=>({...v,[id]:pos}))}>{identity}</DragTarget>:
        <View key={id} pointerEvents="box-none" style={{position:'absolute',left:frame.x,top:frame.y,
          width:frame.width,height:frame.height,justifyContent:'flex-end',borderRadius:16,overflow:'hidden'}}>
          {identity}
        </View>;
    })}
    {/* Explicit horizontal constraints let Yoga measure every wrapped row before bottom anchoring. */}
    <View onLayout={({nativeEvent:{layout}})=>{setControls(layout.height+8);onControlsHeight(layout.height+8);}}
      style={{position:'absolute',bottom:8,left:4,right:4,borderRadius:14,padding:5,backgroundColor:colors.surface}}>
      <Row style={{justifyContent:'center',gap:4}}>
        <Button compact danger onPress={leave}>{copyText('End call')}</Button>
        <Button compact secondary onPress={()=>{
          const value=!mediaChoices.current.muted;
          mediaChoices.current.muted=value;
          dispatch({type:'mute',value});
          setMuted(value);
        }}>{muted?'Unmute':'Mute'}</Button>
        {call.video&&<Button compact secondary onPress={()=>{
          const value=!mediaChoices.current.cameraEnabled;
          mediaChoices.current.cameraEnabled=value;
          dispatch({type:'camera',value});
          setCamera(value);
        }}>{camera?'Camera off':'Camera on'}</Button>}
        <Button compact secondary disabled={!readyToPlay} onPress={()=>{setMinimized(true);play();}}>{copyText('Play a game')}</Button>
        {!p.selectedMatch&&<Button compact secondary onPress={()=>setMinimized(!minimized)}>{compact?'Expand':'Minimize'}</Button>}
      </Row></View>
  </View>;
}
