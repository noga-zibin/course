// Copied beside index.ts only in the disposable CI checkout. Use the actual
// conversation UI, with a deterministic two-player mailbox and local files.
import React,{useState} from 'react';
import {Keyboard,Platform,StatusBar,View} from 'react-native';
import {SafeAreaProvider,SafeAreaView} from 'react-native-safe-area-context';
import {GestureHandlerRootView} from 'react-native-gesture-handler';
import look from './look.json';
import {Context} from './src/ui/context';
import {Chats} from './src/ui/Chats';
import {ChatViewport} from './src/ui/ChatViewport';
import {PresenceProvider} from './src/ui/Presence';
import {colors} from './src/ui/components';
import {baseUrl,materialize,store} from './mailbox';

const room={id:'a'.repeat(64),members:{me:'Sam',peer:'Ada'},title:''};
function stamp(day:number,minute:number){
  const d=new Date();
  d.setDate(d.getDate()+day);
  d.setHours(10,minute,0,0);
  return d.getTime();
}
const items=[
  {room,id:'one',stamp:stamp(-1,14),sender:'me',kind:'text',text:'Hi from yesterday',status:'read'},
  {room,id:'two',stamp:stamp(0,15),sender:'peer',kind:'text',text:'Good morning'},
];
function post(id:string,text:string,mime=''){
  const kind=!mime?'text':mime.startsWith('image/')?'photo':mime.startsWith('video/')?'movie':'file';
  items.push({room,id,stamp:stamp(0,14+items.length),sender:'me',kind,text,status:'read'});
}
export async function uploadFile(url,headers,item){
  await store(item);
  post(item.id,item.name,item.mime);
  return {ok:true};
}
const actions={
  async messengerRequest(method,path){
    if(path.endsWith('/info'))return room;
    if(path.startsWith('/users?'))return [{id:'peer',display_name:'Ada',...look}];
    if(path==='/messenger/people')return [];
    if(path==='/messenger/presence')return {online:['peer']};
    if(method!=='GET')return {};
    return {items:path.includes('/inbox')?items.slice(-1):items.slice(),room,older:null};
  },
  async queueChat(_,id,text,file){
    if(file)await store({id,file});
    post(id,text,file?.type);
  },
};
const p={baseUrl,account:{id:'me',password:'fixture'},locale:'en-US',myMatches:[],
  authConfig:{google_client_id:'visual-fixture'},profiles:{},network:true,actions,notifications:[],chatDrafts:[]};
const run=async task=>{await task();};
const context={p,run};
export default function Fixture(){
  // XCTest can finish entering text before the simulated keyboard arrives.
  // Expose the completed OS transitions without changing the chat layout.
  const [keyboard,setKeyboard]=useState(false);
  React.useEffect(()=>{
    if(Platform.OS!=='ios')return;
    const show=Keyboard.addListener('keyboardDidShow',()=>setKeyboard(true));
    const hide=Keyboard.addListener('keyboardDidHide',()=>setKeyboard(false));
    return ()=>{show.remove();hide.remove();};
  },[]);
  const [shared,setShared]=useState([]);
  const [index,setIndex]=useState(0);
  // The test harness stages an incoming share through the menu. The real
  // draft preview, send buttons, upload handlers and feed still run.
  const open=async()=>{
    if(index<3){
      setShared([await materialize(index)]);
    }else if(index>3){
      setShared([{...await materialize(2),id:'audio-review'}]);
    }else{
      for(let n=0;n<30;n++)post('row'+n,'Scroll message '+(n+1));
    }
    setIndex(index+1);
  };
  return <GestureHandlerRootView style={{flex:1}}>
    <SafeAreaProvider><PresenceProvider p={p} enabled><Context.Provider value={context}>
      <SafeAreaView style={{flex:1,backgroundColor:colors.background}}>
        <StatusBar barStyle="light-content"/>
        <View testID={Platform.OS==='ios'?(keyboard?'chat-keyboard-open':'chat-keyboard-closed'):undefined}
          style={{flex:1,flexDirection:'row',minHeight:0}}>
          <ChatViewport callHeight={0}>
            <Chats fill menu={{open,expanded:false}} friend="" friendCode="" initialRoom={room.id}
              shared={shared} removeShared={async()=>setShared([])} />
          </ChatViewport>
        </View>
      </SafeAreaView>
    </Context.Provider></PresenceProvider></SafeAreaProvider>
  </GestureHandlerRootView>;
}
