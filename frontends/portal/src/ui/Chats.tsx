import {ANIMAL_EMOJI} from '../core/reactions';
import {isOnline} from '../platform/connectivity';
import {PhotoPaste} from './PhotoPaste';
import {ChatAttachment} from './ChatAttachment';
import {ChatCamera} from './ChatCamera';
import {uploadFile} from '../platform/chat-share';
import {MAX_CHAT_ATTACHMENT_BYTES,type DraftItem} from '../platform/chat-share-types';
import {launchCameraAsync,launchImageLibraryAsync,requestCameraPermissionsAsync} from 'expo-image-picker';
import {getDocumentAsync} from 'expo-document-picker';
import {PresenceDot} from './Presence';
import {friendInviteUrl} from '../core/links';
import {notificationTarget} from '../core/notifications';
import React,{useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {AppState,Dimensions,Image,Linking,Modal,Platform,Pressable,ScrollView,StyleSheet,Text,TextInput,View,type ViewStyle,useWindowDimensions} from 'react-native';
import {randomUUID} from 'expo-crypto';
import {getItem,setItem} from '../platform/storage';
import {readContacts,type PhoneContact} from '../platform/contact-book';
import {RecipientPicker, type Recipients} from './RecipientPicker';
import GoogleContactsButton from './GoogleContactsButton';
import {shareInvite} from '../platform/share';
import {Button,Copy,Dialog,Field,Notice,Row,Title,colors,usePendingAction} from './components';
import {NavigationGlyph} from './NavigationGlyph';
import {MenuGlyph} from './MenuGlyph';
import {copyText} from '../platform/i18n';
import {useApp} from './context';
import type {Call} from './CallOverlay';
import type {ChatDraft,InAppNotification,Match} from '../core/types';
import {matchGameName} from './match-game';
import {isSinglePlayerMatch} from './match-kind';
import {useReadNotifications} from './useReadNotifications';

type Room={id:string;title:string;members:Record<string,string>};
type Item={id:string;stamp:number;room:Room;sender:string;kind:'text'|'match'|'audio'|'video'|'photo'|'movie'|'file';text:string;match_event?:'joined'|'invited'|'rematch';match_id?:string;game_name?:string;pageIndex?:number;status?:'delivered'|'read'|'pending'|'sent'};
type ListSummary={room:string;unread:number;muted:boolean;latest:string|null;sender:string|null;status?:Item['status'];title?:string};
type Page={summaries?:Record<string,ListSummary>;items:Item[];older:number|null;room?:Room};
// Older join records use the server's deterministic UUIDv5. Client invites used UUIDv4.
const joinedMatch=(i:Item)=>i.kind==='match'&&(i.match_event?i.match_event==='joined':i.id[14]==='5');
const summary=(i:Item)=>i.kind==='text'?i.text:i.kind==='photo'?'Photo':i.kind==='movie'?'Video':i.kind==='file'?i.text:i.match_event==='rematch'?'Rematch':joinedMatch(i)?'Joined the game':i.kind==='match'?'Game invitation':i.kind==='video'?'Video call':'Audio call';
function calendarDay(value:Date){
  return Date.UTC(value.getFullYear(),value.getMonth(),value.getDate());
}
function useToday(){
  const [today,setToday]=useState(()=>calendarDay(new Date()));
  useEffect(()=>{
    let timer:ReturnType<typeof setTimeout>;
    function refresh(){
      clearTimeout(timer);
      const now=new Date(),next=new Date(now);
      setToday(calendarDay(now));
      next.setHours(24,0,0,0);
      timer=setTimeout(refresh,next.getTime()-now.getTime());
    }
    refresh();
    const subscription=AppState.addEventListener('change',state=>{if(state==='active')refresh();});
    return ()=>{clearTimeout(timer);subscription.remove();};
  },[]);
  return today;
}
function separatorDate(stamp:number,today:number,locale:string){
  const date=new Date(stamp),days=(today-calendarDay(date))/86400000;
  if(days===0)return copyText('Today');
  if(days===1)return copyText('Yesterday');
  return date.toLocaleDateString(locale,{year:'numeric',month:'short',day:'numeric'});
}
function messageDate(stamp:number,locale:string,today=calendarDay(new Date()),call=false){
  const date=new Date(stamp),days=(today-calendarDay(date))/86400000;
  if(days===0)return date.toLocaleTimeString(locale,{hour:'numeric',minute:'2-digit'});
  if(days===1)return copyText('Yesterday');
  if(days>1&&days<=(call?7:6))return date.toLocaleDateString(locale,{weekday:'long'});
  if(call)return date.toLocaleDateString(locale,{month:'numeric',day:'numeric',year:'2-digit'});
  return date.toLocaleDateString(locale,{month:'short',day:'numeric',...(date.getFullYear()!==new Date(today).getUTCFullYear()?{year:'numeric' as const}:{})});
}
function Checks({status}:{status?:Item['status']}){
  if(status==='pending')return null;
  const double=status==='delivered'||status==='read';
  return <View accessible accessibilityLabel={copyText(status==='read'?'Read':double?'Delivered':'Sent')}>
    <NavigationGlyph kind={double?'doubleCheck':'check'} size={18} color={status==='read'?'#69bbff':colors.muted}/>
  </View>;
}
const isGroup=(room:Room)=>Object.keys(room.members).length>2;
const name=(room:Room,me:string)=>isGroup(room)&&room.title
  ? room.title : Object.entries(room.members).filter(([id])=>id!==me).map(([,n])=>n).join(', ');
const messageKey=(item:Item)=>[item.room.id,item.sender,item.id].join('/');
const peer=(room:Room,me:string)=>Object.keys(room.members).length===2?Object.keys(room.members).find(id=>id!==me):undefined;
const recent=(items:Item[])=>Array.from(new Map(items.map(i=>[i.room.id,i])).values()).sort((a,b)=>a.stamp-b.stamp);

function useFeed(path:string,scope:string,inbox=false,selectedRoom?:string){
  const {p}=useApp();
  const selected=useRef(selectedRoom);selected.current=selectedRoom;
  const acceptSummary=useRef<(value:ListSummary)=>void>(()=>{});
  const [page,setPage]=useState<Page>({items:[],older:null}),[error,setError]=useState('');
  const refresh=useRef<()=>Promise<void>>(async()=>{}), history=useRef<()=>Promise<void>>(async()=>{});
  useEffect(()=>{
    let alive=true,timer:ReturnType<typeof setTimeout>,busy:Promise<void>|undefined,cursor=0,statusCursor=0,summaryCursor=-1;
    const cache='buildplay.chat.'+JSON.stringify([scope,path]);
    let state:Page={items:[],older:null},initialized=false;
    setPage(state);setError('');
    const api=p.actions.messengerRequest;
    const merge=(items:Item[])=>{
      const sorted=Array.from(new Map(items.map(i=>[messageKey(i),i])).values()).sort((a,b)=>a.stamp-b.stamp);
      return inbox?recent(sorted):sorted;
    };
    const delivered=async(items:Item[])=>{
      const own=p.account?.canonical_user_id||p.account?.id;
      const messages=items.filter(i=>i.sender!==own).map(i=>({room:i.room.id,sender:i.sender,id:i.id}));
      if(messages.length)await api('POST','/messenger/acknowledge',{state:'delivered',messages});
    };
    const persist=()=>{
      // Retain complete recent pages, so Earlier messages can resume at their exact boundary.
      let saved=state;
      if(state.items.length>120){
        const skipped=state.items[state.items.length-121].pageIndex;
        if(skipped!==undefined){
          const start=state.items.findIndex(item=>(item.pageIndex??-1)>skipped);
          if(start>0)saved={...state,items:state.items.slice(start),older:state.items[start].pageIndex??state.older};
        }
      }
      return setItem(cache,JSON.stringify({state:saved,cursor,statusCursor,summaryCursor})).catch(()=>{});
    };
    const pageItems=(response:{items:Item[];older:number|null})=>response.items.map(i=>({...i,pageIndex:response.older??0}));
    acceptSummary.current=value=>{
      state={...state,summaries:{...state.summaries,[value.room]:value}};
      setPage(state);void persist();
    };
    async function update(){
      do {
        const params=new URLSearchParams();
        if(initialized){
          params.set('after',String(cursor));
          if(path.includes('/rooms/'))params.set('status_after',String(statusCursor));
        }
        const missing=inbox?[...new Set([selected.current,...state.items.map(i=>i.room.id)])]
          .filter((id):id is string=>!!id&&/^[a-f0-9]{64}$/.test(id)&&!state.summaries?.[id]):[];
        if(inbox){
          params.set('summary_after',String(summaryCursor));
          if(missing.length)params.set('summary_rooms',missing.slice(0,24).join(','));
        }
        const next=await api('GET',path+(params.toString()?'?'+params:''));
        if(!alive)return;
        await delivered(next.items);if(!alive)return;
        const changes=new Map<string,Item['status']>((next.receipts?.items??[]).map((row:Item)=>[row.id,row.status]));
        if(initialized && next.items.length===0 && !changes.size && !Object.keys(next.summaries?.rooms??{}).length && !next.summaries?.more){setError('');return;}
        const items=merge([...state.items,...pageItems(next)]).map(item=>item.sender===(p.account?.canonical_user_id||p.account?.id)&&changes.has(item.id)&&item.status!=='read'?{...item,status:changes.get(item.id)}:item);
        statusCursor=next.receipts?.items.at(-1)?.stamp??statusCursor;
        summaryCursor=next.summaries?.cursor??summaryCursor;
        state={items,summaries:{...state.summaries,...next.summaries?.rooms},room:next.room??state.room,older:initialized?state.older:next.older};
        cursor=next.items.at(-1)?.stamp??cursor;initialized=true;
        setPage(state);setError('');
        await persist();
        if(!next.more&&!next.receipts?.more&&!next.summaries?.more&&!(next.summaries&&missing.length>24))break;
      } while(alive);
    }
    const restored=(async()=>{
      const raw=await getItem(cache).catch(()=>null);
      if(!raw||!alive)return;
      try{
        const saved=JSON.parse(raw);
        if(!Array.isArray(saved.state?.items)||!Number.isSafeInteger(saved.cursor))return;
        state=saved.state;cursor=saved.cursor;statusCursor=saved.statusCursor??0;summaryCursor=saved.summaryCursor??-1;
        initialized=true;setPage(state);
      }catch{}
    })();
    const sync=()=>busy??(busy=restored.then(()=>alive?update():undefined).catch(e=>{if(alive)setError(isOnline()?e.message:'');}).finally(()=>{busy=undefined;}));
    refresh.current=sync;
    history.current=async()=>{
      await sync();
      if(!alive||!state.older)return;
      const previous=await api('GET',path+'?before='+state.older+(inbox?'&summary_after='+summaryCursor:''));
      if(alive)await delivered(previous.items);
      if(alive){state={...state,summaries:{...state.summaries,...previous.summaries?.rooms},older:previous.older,items:merge([...pageItems(previous),...state.items])};setPage(state);await persist();}
    };
    async function poll(){if(AppState.currentState==='active'&&(Platform.OS!=='web'||!document.hidden))await sync();if(alive)timer=setTimeout(()=>void poll(),inbox?4000:2000);}
    void restored.then(()=>{if(alive)void poll();});
    return ()=>{alive=false;clearTimeout(timer);};
  },[path,scope,p.actions,inbox]);
  return {page,error,acceptSummary:(value:ListSummary)=>acceptSummary.current(value),refresh:()=>refresh.current(),older:()=>history.current()};
}
function playersOf(match:Match) {
  if(isSinglePlayerMatch(match))return [];
  return [...new Set(match.players.map(p=>p.user_id).filter((id):id is string=>!!id))].sort();
}
function referencedMatch(item:Item,matches:Match[]){
  return matches.find(m=>item.match_id?m.id===item.match_id:!!m.invite_code&&m.invite_code===item.text);
}
type TranscriptRow =
  | {key:string;stamp:number;kind:'message';item:Item}
  | {key:string;stamp:number;kind:'match';match:Match}
  | {key:string;stamp:number;kind:'draft';draft:ChatDraft};
function Avatar({label,index=0,id,picture,size=40}:{label:string;index?:number;id?:string;picture?:string;size?:number}){
  const [failedPicture,setFailedPicture]=useState<string>();
  const dimensions={width:size,height:size,borderRadius:size/2};
  return <View style={[s.avatar,dimensions,{backgroundColor:['#bacbff','#b3eddf','#efc5e9','#f5d4a1'][index%4]}]}>
    {picture&&picture!==failedPicture?<Image accessible={false} source={{uri:picture}} style={dimensions} onError={()=>setFailedPicture(picture)}/>:
      <Copy style={{color:'#192438',fontWeight:'800',...(size>40&&{fontSize:size/2})}}>{label.trim().slice(0,1).toUpperCase()}</Copy>}
    <PresenceDot id={id} overlay/>
  </View>;
}
type ShareProps={matchReactionId?:string;shared?:DraftItem[];removeShared?:(id?:string)=>Promise<void>;revealSharedDraft?:()=>void;endedCalls?:ReadonlySet<string>};
function FriendCode({open}:{open:(ids:string[])=>Promise<void>}){
  const {p,run}=useApp(),api=p.actions.messengerRequest;
  const [code,setCode]=useState(''),[error,setError]=useState('');
  const [person,setPerson]=useState<{id:string;display_name:string;picture_url:string;name_color:string}|null>(null);
  const {pending,perform}=usePendingAction();
  useEffect(()=>{
    if(!/^[a-z]{4,128}$/.test(code))return;
    let active=true;
    const timer=setTimeout(()=>void api('GET','/friends/'+code).then(result=>{
      if(active)setPerson(result);
    },err=>{if(active)setError(err.message);}),200);
    return ()=>{active=false;clearTimeout(timer);};
  },[api,code]);
  return <View style={{gap:8}}><Field label="Friend’s user code" autoCapitalize="none" autoCorrect={false} maxLength={128}
    value={code} onChangeText={value=>{setPerson(null);setError('');setCode(value.trim().toLowerCase());}}/>
    {!!error&&<Notice error>{error}</Notice>}
    {person&&<Row>{person.picture_url?<Image accessibilityLabel={person.display_name} source={{uri:new URL(person.picture_url,p.baseUrl).href}} style={{width:40,height:40,borderRadius:20}}/>:<Avatar label={person.display_name}/>}
      <PresenceDot id={person.id}/><Copy style={{color:person.name_color||colors.text}}>{person.display_name}</Copy>
      <Button compact disabled={pending} onPress={()=>perform(()=>run(async()=>{
        const friend=await api('PUT','/friends/'+code);await open([friend.id]);
      }))}>Start chat</Button></Row>}
  </View>;
}
function DraftPhoto({item}:{item:DraftItem}){
  const [uri,setUri]=useState(item.uri);
  useEffect(()=>{
    if(Platform.OS!=='web'||!item.file)return;
    const url=URL.createObjectURL(item.file);
    setUri(url);
    return ()=>URL.revokeObjectURL(url);
  },[item.file]);
  const size={width:160,height:120};
  return uri?<Image source={{uri}} accessibilityLabel="Photo attachment preview" resizeMode="contain" style={size}/>:<View style={size}/>;
}
type ChatGame = {id:string;name:string;allowed_player_counts?:number[]};
const attachmentSources=['Camera','Photos','Files'] as const;
type AttachmentSource=(typeof attachmentSources)[number];
const chatGameLimit=12;
const canPlayInChat=(game:ChatGame)=>game.allowed_player_counts?.some(count=>count>=2)??true;

type ChatMenu = {open:()=>void;expanded:boolean};
type MatchChatNavigation = {close:()=>void;actions:React.ReactNode};

function ChatIcon({label,children,onPress,expanded}: {label:string;children:React.ReactNode;onPress:()=>void|Promise<unknown>;expanded?:boolean}){
  const {pending,perform}=usePendingAction();
  return <Pressable accessibilityRole="button" accessibilityLabel={copyText(label)}
    accessibilityState={{expanded,disabled:pending}} disabled={pending} onPress={()=>perform(onPress)}
    style={({pressed,focused}: {pressed:boolean;focused?:boolean})=>[s.chatIcon,{backgroundColor:pressed?colors.border:colors.raised},
      pending&&{opacity:0.5},focused&&{outlineColor:colors.blue,outlineStyle:'solid',outlineWidth:2}]}>
    {children}
  </Pressable>;
}

function ChatMenuButton({menu}:{menu:ChatMenu}){
  return <ChatIcon label="Menu" onPress={menu.open} expanded={menu.expanded}><MenuGlyph/></ChatIcon>;
}

function MatchChatClose({close}:{close:()=>void}){
  return <ChatIcon label="Close" onPress={close}><NavigationGlyph kind="close"/></ChatIcon>;
}

function MatchChatBar({navigation}:{navigation:MatchChatNavigation}){
  return <>
    <View style={[s.chatBar,{backgroundColor:colors.surface,borderColor:colors.border}]} testID="chat-bar">
      <MatchChatClose close={navigation.close}/>
    </View>
    {navigation.actions}
  </>;
}

function Thread({matchReactionId,shared,removeShared,revealSharedDraft,endedCalls,room,me,scope,readable,onCall,openInvite,back,onPeople,pickGame,muted,setMuted,rename,fill,menu,matchNavigation}:ShareProps & {fill:boolean;muted:boolean;setMuted:(muted:boolean)=>Promise<void>;rename:(title:string)=>Promise<void>;readable:boolean;pickGame:number;room:Room;me:string;scope:string;onCall:(v:Call)=>void;openInvite:(code:string)=>Promise<void>;back:()=>void;onPeople:()=>void;menu?:ChatMenu;matchNavigation?:MatchChatNavigation}){
  const {p,run,openMatch,notify,callGame}=useApp();
  const waitingForCallPlayer=callGame?.room===room.id&&!callGame.ready;
  const path='/messenger/rooms/'+room.id, feed=useFeed(path,scope);
  const {height:windowHeight,width:windowWidth}=useWindowDimensions();
  const transcript=useRef<React.ComponentRef<typeof ScrollView>>(null),viewport=useRef<React.ComponentRef<typeof View>>(null);
  const scroll=useRef({nearBottom:true,y:0,height:0,first:''});
  const sharedDraftRevealed=useRef(false);
  const sharedDraftFrame=useRef<number|null>(null);
  useEffect(()=>()=>{if(sharedDraftFrame.current!==null)cancelAnimationFrame(sharedDraftFrame.current);},[]);
  const onSharedDraftLayout=()=>{
    if(sharedDraftRevealed.current||!revealSharedDraft)return;
    sharedDraftRevealed.current=true;
    sharedDraftFrame.current=requestAnimationFrame(()=>{
      sharedDraftFrame.current=null;
      revealSharedDraft();
    });
  };
  const [draft,setDraft]=useState(''),[games,setGames]=useState(false),[query,setQuery]=useState('');
  const [results,setResults]=useState<ChatGame[]>([]);
  useEffect(()=>{if(pickGame)setGames(true);},[pickGame]);
  const muteAction=usePendingAction();
  const [settings,setSettings]=useState(false);
  const [groupName,setGroupName]=useState('');
  const group=isGroup(room);
  const launchGame=usePendingAction();
  const [gameError,setGameError]=useState('');
  useEffect(()=>{
    if(!games)return;
    let live=true;
    const timer=setTimeout(async()=>{
      const options=new Map<string,ChatGame>();
      try {
        if(query.trim()){
          const matches=await p.actions.suggestGames(query);
          for(const game of matches){if(canPlayInChat(game))options.set(game.id,game);}
        }else{
          for(const path of ['/v2/users/me/saved-games','/v2/games/popular']){
            let cursor:string|null=null;
            do{
              if(!live||options.size>=chatGameLimit)break;
              const params=new URLSearchParams({limit:String(chatGameLimit-options.size)});
              if(cursor)params.set('cursor',cursor);
              const page:{items:ChatGame[];next_cursor:string|null}=await p.actions.messengerRequest('GET',path+'?'+params);
              for(const game of page.items){
                if(canPlayInChat(game)&&!options.has(game.id))options.set(game.id,game);
              }
              cursor=page.next_cursor;
            }while(cursor);
          }
        }
        if(live){setResults([...options.values()]);setGameError('');}
      }catch(error){
        if(live){setResults([...options.values()]);setGameError(error instanceof Error?error.message:'Unable to load games');}
      }
    },180);
    return()=>{live=false;clearTimeout(timer);};
  },[query,games,p.actions]);
  const {pending:sendingText,perform:sendText}=usePendingAction();
  const submitDraft=()=>{
    if(!draft.trim())return;
    return sendText(()=>run(async()=>{
      scroll.current.nearBottom=true;
      const value=draft;
      await p.actions.queueChat(room.id,randomUUID(),value);
      setDraft(current=>current===value?'':current);
    }));
  };
  const [animalsOpen,setAnimalsOpen]=useState(false);
  const reactionBlocked=!!matchReactionId&&p.blockedReactionMatchIds.includes(matchReactionId);
  const chooseAnimal=(emoji:string)=>sendText(()=>run(async()=>{
    scroll.current.nearBottom=true;
    if(matchReactionId){
      if(!await p.actions.sendMatchReaction(matchReactionId,emoji))return;
    }else await p.actions.queueChat(room.id,randomUUID(),emoji);
    setAnimalsOpen(false);
    await feed.refresh();
  }));
  const [picked,setPicked]=useState<DraftItem[]>([]);
  const attachmentButton=useRef<React.ComponentRef<typeof View>>(null);
  const iosAttachmentSource=useRef<AttachmentSource|null>(null);
  const [attachmentMenu,setAttachmentMenu]=useState<{left:number;top:number}|null>(null);
  const [cameraOpen,setCameraOpen]=useState(false);
  const mediaAction=usePendingAction();
  const queued=[...(shared??[]),...picked];
  const removeItem=async(item:DraftItem)=>{
    if(shared?.some(row=>row.id===item.id))await removeShared?.(item.id);
    else setPicked(rows=>rows.filter(row=>row.id!==item.id));
  };
  const sendItem=async(item:DraftItem)=>{
    if(item.text){
      await p.actions.queueChat(room.id,item.id,item.text);
    }else{
      if((item.size??0)>MAX_CHAT_ATTACHMENT_BYTES)throw new Error('Choose a file of 32 MB or less');
      if(Platform.OS==='web'&&item.file&&typeof caches!=='undefined'){
        if(!item.file.size)throw new Error('This file is empty or could not be read. Attach it again.');
        await p.actions.queueChat(room.id,item.id,(item.name||'Attachment').slice(0,200),item.file);
        await removeItem(item);return;
      }
      const account=p.account!;
      const url=p.baseUrl+path+'/attachments/'+item.id+'?filename='+encodeURIComponent((item.name||'Attachment').slice(0,200));
      const result=await uploadFile(url,{'X-User-Id':account.id,'X-User-Password':account.password,'Content-Type':item.mime||'application/octet-stream'},item);
      if(!result.ok)throw new Error('Could not send attachment ('+result.status+').');
    }
    await removeItem(item);await feed.refresh();
  };
  const sendAttachments=async(attachments:Omit<DraftItem,'id'>[])=>{
    for(const attachment of attachments){
      const item={...attachment,id:randomUUID()};
      await run(async()=>{
        scroll.current.nearBottom=true;
        try{await sendItem(item);}
        catch(error){
          setPicked(rows=>[...rows,item]);
          throw error;
        }
      });
    }
  };
  const pickAttachment=(source:AttachmentSource)=>{
    if(source==='Camera'&&Platform.OS==='web'){setCameraOpen(true);return;}
    return mediaAction.perform(()=>run(async()=>{
      if(source==='Files'){
        const result=await getDocumentAsync({type:'*/*',multiple:true,copyToCacheDirectory:true,base64:false});
        if(!result.canceled)await sendAttachments(result.assets.map(asset=>({
          name:asset.name,uri:asset.uri,mime:asset.mimeType,file:asset.file,size:asset.size,
        })));
        return;
      }
      if(source==='Camera'&&!(await requestCameraPermissionsAsync()).granted){
        throw new Error(copyText('Allow camera access to take a photo.'));
      }
      const result=source==='Camera'
        ?await launchCameraAsync({mediaTypes:['images'],quality:1})
        :await launchImageLibraryAsync({mediaTypes:['images','videos'],allowsMultipleSelection:true,quality:1});
      if(!result.canceled)await sendAttachments(result.assets.map(asset=>({
        uri:asset.uri,name:asset.fileName||asset.file?.name||(asset.type==='video'?'Video':'Photo'),
        mime:asset.mimeType||asset.file?.type,file:asset.file,size:asset.fileSize??asset.file?.size,
      })));
    }));
  };
  const [outgoing,setOutgoing]=useState<Item[]>([]);
  const bubbles=useRef(new Map<string,React.ComponentRef<typeof View>>());
  const seen=useRef(new Set<string>());
  const roomNotification=useCallback((item:InAppNotification)=>{
    if(item.event==='audio'||item.event==='video')return false;
    const target=notificationTarget(item.url,p.baseUrl);
    return target?.kind==='chat'&&target.id===room.id;
  },[p.baseUrl,room.id]);
  useReadNotifications(p,readable?roomNotification:null);
  useEffect(()=>{
    let live=true,timer:ReturnType<typeof setTimeout>;
    const check=async()=>{
      if(readable&&AppState.currentState==='active'&&(Platform.OS!=='web'||!document.hidden)){
        const window=Dimensions.get('window');
        let bounds={top:0,bottom:window.height};
        if(Platform.OS!=='web'){
          const container=viewport.current;
          if(!container)return;
          bounds=await new Promise<{top:number;bottom:number}>(resolve=>container.measureInWindow((_x,y,_w,h)=>
            resolve({top:Math.max(0,y),bottom:Math.min(window.height,y+h)})));
        }
        const visible=await Promise.all(feed.page.items.filter(i=>i.sender!==me&&!seen.current.has(messageKey(i))).map(async i=>{
          const view=bubbles.current.get(messageKey(i));
          if(!view)return null;
          if(Platform.OS==='web'){
            const element=view as unknown as HTMLElement, rect=element.getBoundingClientRect();
            const left=Math.max(0,rect.left),right=Math.min(innerWidth,rect.right);
            const top=Math.max(0,rect.top),bottom=Math.min(innerHeight,rect.bottom);
            return right>left&&bottom>top&&element.contains(document.elementFromPoint((left+right)/2,(top+bottom)/2))?i:null;
          }
          return new Promise<Item|null>(resolve=>view.measureInWindow((x,y,w,h)=>
            resolve(w>0&&h>0&&x+w>0&&x<window.width&&bounds.bottom>bounds.top&&y+h>bounds.top&&y<bounds.bottom?i:null)));
        }));
        const messages=visible.filter((i):i is Item=>!!i);
        for(let start=0;live&&start<messages.length;start+=50){
          const batch=messages.slice(start,start+50);
          await p.actions.messengerRequest('POST','/messenger/acknowledge',{state:'read',messages:batch.map(i=>({id:i.id,room:room.id,sender:i.sender}))});
          batch.forEach(i=>seen.current.add(messageKey(i)));
        }
      }
    };
    const poll=async()=>{try{await check();}catch{}finally{if(live)timer=setTimeout(poll,1200);}};
    void poll();
    return()=>{live=false;clearTimeout(timer);};
  },[feed.page.items,me,p.actions,room.id,readable]);
  const send=async(kind:Item['kind'],text='')=>{
    const id=randomUUID();
    setOutgoing(items=>[...items,{id,stamp:Date.now(),room,sender:me,kind,text,status:'pending',match_id:kind==='match'?text:undefined}]);
    try{await p.actions.messengerRequest('POST',path,{nonce:id,kind,text});}
    catch(error){setOutgoing(items=>items.filter(i=>i.id!==id));throw error;}
    setOutgoing(items=>items.map(i=>i.id===id?{...i,status:'sent'}:i));
    if(kind==='audio'||kind==='video')onCall({room:room.id,id,video:kind==='video',members:room.members});
    await feed.refresh();
  };
  useEffect(()=>{const saved=new Set(feed.page.items.map(i=>i.id));setOutgoing(items=>items.filter(i=>!saved.has(i.id)));},[feed.page.items]);
  const messages=[...feed.page.items,...outgoing.filter(item=>!feed.page.items.some(i=>i.id===item.id&&i.sender===me))];
  const membership=Object.keys(room.members).sort().join(',');
  const matchEvents=messages.filter(i=>i.kind==='match');
  const sharedCodes=new Set(matchEvents.map(i=>i.text)),sharedIds=new Set(matchEvents.map(i=>i.match_id));
  const timeline:TranscriptRow[]=messages.map(item=>({kind:'message',key:messageKey(item),stamp:item.stamp,item}));
  for(const match of p.myMatches){
    if(playersOf(match).join(',')===membership&&!sharedIds.has(match.id)&&!sharedCodes.has(match.invite_code||'')){
      timeline.push({kind:'match',key:'match/'+match.id,stamp:Date.parse(match.created_at),match});
    }
  }
  for(const draft of p.chatDrafts??[]){
    if(draft.room===room.id&&!messages.some(i=>i.id===draft.id&&i.sender===me)){
      timeline.push({kind:'draft',key:'draft/'+draft.id,stamp:draft.stamp,draft});
    }
  }
  timeline.sort((a,b)=>a.stamp-b.stamp);
  const today=useToday();
  const heading=name(room,me);
  const time=(stamp:number)=>new Date(stamp).toLocaleTimeString(p.locale,{hour:'numeric',minute:'2-digit'});
  const renderMatchEvent=(item:Item)=>{
    const match=referencedMatch(item,p.myMatches);
    const title=(match&&matchGameName(match,p))||item.game_name||copyText('Multiplayer game');
    const played=joinedMatch(item)||item.match_event==='rematch';
    const id=match?.id||(played?item.match_id:undefined);
    return <View style={{gap:4}}>
      <Copy small>{copyText(summary(item))}</Copy>
      <Button compact secondary onPress={()=>run(()=>id?openMatch(id,match):openInvite(item.text))}>
        {title} · {copyText(played||match?'Open match':'Open game invitation')}
      </Button>
    </View>;
  };
  const renderRow=(row:TranscriptRow)=>{
    if(row.kind==='match')return <View style={[s.bubble,s.theirs]}>
      <Copy small muted>{time(row.stamp)}</Copy>
      <Button compact secondary onPress={()=>run(()=>openMatch(row.match.id,row.match))}>
        {matchGameName(row.match,p)||copyText('Multiplayer game')} · {copyText('Open match')}
      </Button>
    </View>;
    if(row.kind==='draft'){
      const item=row.draft;
      return <View style={[s.bubble,s.mine]}>
        <Copy selectable>{item.text}</Copy>
        <Copy small muted>{item.error||copyText(p.network?'Sending…':'Saved locally · waiting to sync')}</Copy>
        {!!item.error&&<Button compact secondary onPress={()=>run(()=>p.actions.removeChatDraft(item.id))}>Remove</Button>}
      </View>;
    }
    const i=row.item;
    const own=i.sender===me;
    const message=i.kind==='text'&&i.text.split(/(https?:\/\/[^\s]+)/gi).map((part,index)=>/^https?:\/\//i.test(part)
      ? <Text accessibilityRole="link" key={index} onPress={()=>run(()=>Linking.openURL(part))} style={{textDecorationLine:'underline'}}>{part}</Text>
      : part);
    return <View collapsable={false} ref={view=>{if(view)bubbles.current.set(messageKey(i),view);else bubbles.current.delete(messageKey(i));}} style={[s.bubble,own?s.mine:s.theirs]}>
        {group&&!own&&<Copy small numberOfLines={1} style={{color:colors.blue,fontWeight:'700'}}>{room.members[i.sender]}</Copy>}
        {['photo','movie','file'].includes(i.kind)?<ChatAttachment name={i.text} kind={i.kind} url={p.baseUrl+path+'/attachments/'+encodeURIComponent(i.sender)+'/'+i.id}/>:
        i.kind==='text'?<Copy selectable style={{writingDirection:'auto',textAlign:'auto'}}>
          {Platform.OS==='web'?<span dir="auto" style={{display:'block',textAlign:'start',overflowWrap:'anywhere'}}>{message}</span>:message}
        </Copy>:i.kind==='match'?renderMatchEvent(i):
        <View style={{gap:4}}><Row><NavigationGlyph kind={i.kind==='video'?'video':'calls'} size={18}/>
          <Copy>{copyText(i.sender===me?'Outgoing':'Incoming')} · {copyText(summary(i))}</Copy></Row>
          {Date.now()-i.stamp<180000&&!endedCalls?.has(room.id+'/'+i.id)?<Button compact secondary onPress={()=>onCall({room:room.id,id:i.id,video:i.kind==='video',members:room.members})}>Join call</Button>:
            <Button compact secondary onPress={()=>run(()=>send(i.kind))}>Call again</Button>}</View>}
        <View style={s.messageMeta}><Copy muted style={s.messageTime}>{time(i.stamp)}</Copy>{own&&<Checks status={i.status}/>}</View>
      </View>;
  };

  const days=new Map<number,TranscriptRow[]>();
  for(const row of timeline){
    const day=calendarDay(new Date(row.stamp));
    const rows=days.get(day);
    if(rows)rows.push(row);
    else days.set(day,[row]);
  }
  const children:React.ReactElement[]=[],stickyHeaders:number[]=[];
  if(feed.page.older!==null)children.push(
    <Button key="older" compact secondary onPress={()=>run(feed.older)}>Earlier messages</Button>
  );
  if(!timeline.length)children.push(<Copy key="empty" muted>Send the first message or invite the group to a game.</Copy>);
  for(const [day,rows] of days){
    const header=<View key={'date/'+day} pointerEvents="none" style={s.dateHeader}>
      <View style={s.datePill}><Copy small accessibilityRole="header" style={{fontWeight:'700'}}>
        {separatorDate(rows[0].stamp,today,p.locale)}
      </Copy></View>
    </View>;
    const messages=<View key={'messages/'+day} style={s.dayRows}>
      {rows.map(row=><React.Fragment key={row.key}>{renderRow(row)}</React.Fragment>)}
    </View>;
    if(Platform.OS==='web'){
      // The section boundary pushes its CSS sticky header away as the next day arrives.
      children.push(<View key={day} style={s.dayRows}>{header}{messages}</View>);
    }else{
      // Native ScrollView handles the same handoff between its direct sticky children.
      stickyHeaders.push(children.length);
      children.push(header,messages);
    }
  }

  const gameOptions=<View style={s.section}><Row>
        <View style={{flex:1,minWidth:0}}><Field label="Find a game" value={query} onChangeText={setQuery}/></View>
        <Button compact secondary onPress={()=>setGames(false)}>Done</Button>
      </Row>
      {gameError&&<Notice error>{gameError}</Notice>}
      {waitingForCallPlayer&&<Copy muted>{copyText('Waiting for others to join…')}</Copy>}
      {results.map(game=><Button key={game.id} compact secondary disabled={launchGame.pending||waitingForCallPlayer} onPress={()=>launchGame.perform(()=>run(async()=>{
        if(callGame?.room===room.id){await callGame.start(game.id);return;}
        const count=Object.keys(room.members).length;
        const allowed=game.allowed_player_counts||[2];
        const target=allowed.find(n=>n>=count)??Math.max(...allowed);
        const match=await p.actions.messengerRequest('POST','/matches',{game_id:game.id,target_player_count:target,client_match_id:randomUUID()});
        await send('match',match.id);await openMatch(match.id,match);
      }))}>{game.name}</Button>)}
      {p.myMatches.filter(m=>m.match_kind==='multiplayer'&&!m.cloud_pending&&m.status!=='over').map(m=><Button key={m.id} secondary compact onPress={()=>run(()=>send('match',m.id))}>Share {matchGameName(m,p)||m.game_id} match</Button>)}</View>;
  const attachmentDrafts=queued.map(item=><View key={item.id} style={s.section}>{item.mime?.startsWith('image/')&&<DraftPhoto item={item}/>}<Copy numberOfLines={3}>{item.text||item.name}</Copy><Row>
    <Button compact disabled={mediaAction.pending} onPress={()=>mediaAction.perform(()=>run(()=>sendItem(item)))}>Send to {heading}</Button>
    <Button compact secondary disabled={mediaAction.pending} onPress={()=>run(()=>removeItem(item))}>Remove</Button></Row></View>);

  return <View style={[s.threadFrame,fill&&s.fill,{backgroundColor:colors.background}]}>
    <View style={[s.chatBar,{backgroundColor:colors.surface,borderColor:colors.border}]} testID="chat-bar">
      {matchNavigation?<MatchChatClose close={matchNavigation.close}/>
        :menu?<ChatMenuButton menu={menu}/>:<ChatIcon label="Chats" onPress={back}><NavigationGlyph kind="back"/></ChatIcon>}
      <Pressable accessibilityRole="button" accessibilityLabel={heading} accessibilityHint={copyText('Conversation options')}
        accessibilityState={{expanded:settings}} style={s.chatIdentity}
        onPress={()=>{setGroupName(room.title||'');setSettings(true);}}>
        <Avatar id={peer(room,me)} label={heading}/>
        <Copy numberOfLines={1} style={s.chatName}>{heading}</Copy>
        {muted&&<NavigationGlyph kind="bellOff" color={colors.muted} size={16}/>}
      </Pressable>
      <ChatIcon label="Audio call" onPress={()=>run(()=>send('audio'))}><NavigationGlyph kind="calls"/></ChatIcon>
      <ChatIcon label="Video call" onPress={()=>run(()=>send('video'))}><NavigationGlyph kind="video"/></ChatIcon>
    </View>
    {matchNavigation?.actions}
    <Dialog visible={settings} title={heading} onClose={()=>setSettings(false)}>
      <Row>
        {(menu||matchNavigation)&&<Button compact secondary onPress={()=>{setSettings(false);back();}}>Chats</Button>}
        <Button compact secondary icon={<NavigationGlyph kind="games" size={18}/>} onPress={()=>{setSettings(false);setGames(true);}}>Play</Button>
        <Button secondary compact icon={<NavigationGlyph kind={muted?'bellOff':'notifications'} size={18}/>} disabled={muteAction.pending}
          onPress={()=>muteAction.perform(()=>run(()=>setMuted(!muted)))}>{copyText(muted?'Unmute chat':'Mute chat')}</Button>
      </Row>
      {group&&<View style={s.section}>
        <Field label="Group name" value={groupName} maxLength={80} onChangeText={setGroupName}/>
        <Button compact secondary disabled={!groupName.trim()||groupName.trim()===room.title}
          onPress={()=>run(()=>rename(groupName.trim()))}>Save group name</Button>
      </View>}
      <Title small>{copyText('Participants')}</Title>
      {Object.entries(room.members).map(([id,label])=><Row key={id}><PresenceDot id={id}/><Copy style={{flex:1}}>{label}</Copy>
        {id!==me&&<Button compact secondary onPress={()=>run(async()=>{
          await p.actions.messengerRequest('PUT','/messenger/blocks/'+encodeURIComponent(id));
          setSettings(false);onPeople();
        })}>Block</Button>}</Row>)}
    </Dialog>
    {games&&(fill?<ScrollView style={s.threadOptions} contentContainerStyle={s.optionsContent} keyboardShouldPersistTaps="handled">{gameOptions}</ScrollView>:gameOptions)}
    {feed.error&&<Notice error>{feed.error}</Notice>}
    <View ref={viewport} collapsable={false} style={fill?s.fill:{maxHeight:Math.max(120,Math.floor(windowHeight*0.40))}}>
    <ScrollView ref={transcript} testID="chat-transcript" style={fill?s.fill:undefined} contentContainerStyle={[s.timeline,fill&&s.fullTimeline]}
      stickyHeaderIndices={Platform.OS==='web'?undefined:stickyHeaders} nestedScrollEnabled keyboardShouldPersistTaps="handled" scrollEventThrottle={16}
      onLayout={()=>{if(scroll.current.nearBottom)transcript.current?.scrollToEnd({animated:false});}}
      onScroll={({nativeEvent:{contentOffset,contentSize,layoutMeasurement}})=>{
        scroll.current.y=contentOffset.y;
        scroll.current.nearBottom=contentOffset.y+layoutMeasurement.height>=contentSize.height-32;
      }} onContentSizeChange={(_width,height)=>{
        const previous=scroll.current,first=timeline[0]?.key;
        if(previous.nearBottom)transcript.current?.scrollToEnd({animated:false});
        else if(previous.first&&first!==previous.first&&timeline.some(row=>row.key===previous.first)){
          transcript.current?.scrollTo({y:previous.y+height-previous.height,animated:false});
        }
        previous.height=height;previous.first=first||'';
      }}>
      {children}
    </ScrollView></View>
    {fill?!!queued.length&&<ScrollView style={s.threadOptions} contentContainerStyle={s.section} keyboardShouldPersistTaps="handled">{attachmentDrafts}</ScrollView>:attachmentDrafts}
    {animalsOpen&&<Row>{ANIMAL_EMOJI.map(emoji=><Button compact secondary key={emoji} disabled={sendingText||reactionBlocked} onPress={()=>chooseAnimal(emoji)}>{emoji}</Button>)}</Row>}
    <Row style={[s.composerBar,{backgroundColor:colors.surface,borderColor:colors.border}]}>
      <View ref={attachmentButton} collapsable={false}>
        <Button secondary compact label="Add attachment" expanded={!!attachmentMenu} disabled={mediaAction.pending}
          onPress={()=>attachmentButton.current?.measureInWindow((x,y)=>setAttachmentMenu({
            left:Math.max(4,Math.min(x,windowWidth-136)),top:y,
          }))}>+</Button>
      </View>
      <PhotoPaste onError={()=>notify('Could not paste this photo. Choose a photo of 32 MB or less.')}
        onPhoto={photo=>{void sendAttachments([photo]);}}>
        <TextInput accessibilityLabel="Message" placeholder="Message" placeholderTextColor={colors.muted} style={s.composer}
        value={draft} maxLength={2000} onChangeText={setDraft} returnKeyType="send"
        {...(Platform.OS==='web'?{blurOnSubmit:false}:{submitBehavior:'submit' as const})}
        onSubmitEditing={submitDraft}/></PhotoPaste>
      <Button compact secondary label={copyText('Emoji')} expanded={animalsOpen} onPress={()=>setAnimalsOpen(!animalsOpen)}>☺</Button>
      <Button compact label={copyText('Send')} disabled={sendingText||!draft.trim()} onPress={submitDraft}>➤</Button></Row>
    <Modal visible={!!attachmentMenu} transparent onRequestClose={()=>setAttachmentMenu(null)} onDismiss={()=>{
      const source=iosAttachmentSource.current;
      iosAttachmentSource.current=null;
      if(source)void pickAttachment(source);
    }}>
      {attachmentMenu&&
      <View style={{flex:1}}>
        <Pressable style={StyleSheet.absoluteFill} onPress={()=>setAttachmentMenu(null)}
          accessibilityRole="button" accessibilityLabel={copyText('Close attachment menu')}/>
        <View pointerEvents="box-none" style={{position:'absolute',left:attachmentMenu.left,
          top:0,height:attachmentMenu.top,justifyContent:'flex-end'}}>
          <View style={s.attachmentMenu}>
            {attachmentSources.map(source=><Button key={source} compact secondary onPress={()=>{
              setAttachmentMenu(null);
              // iOS can present its picker once the attachment menu's modal has dismissed.
              if(Platform.OS==='ios')iosAttachmentSource.current=source;
              else return pickAttachment(source);
            }}>{source}</Button>)}
          </View>
        </View>
      </View>}
    </Modal>
    {cameraOpen&&<ChatCamera onClose={()=>setCameraOpen(false)} onPhoto={photo=>{
      setCameraOpen(false);void sendAttachments([photo]);
    }}/>}
    {/* Wait until the conversation and the shared draft are both laid out. */}
    {!!shared?.length&&(feed.page.room||feed.error)&&
      <View collapsable={false} onLayout={onSharedDraftLayout}/>}
  </View>;
}

export function Chats({matchReactionId,initialMembers,shared,removeShared,revealSharedDraft,endedCalls,initialRoom,friend,friendCode,onCall,openInvite,readable=true,pickGame=0,fill=false,menu,matchNavigation}:ShareProps & {fill?:boolean;initialMembers?:string;readable?:boolean;pickGame?:number;initialRoom:string;friend:string;friendCode:string;onCall:(v:Call)=>void;openInvite:(v:string)=>Promise<void>;menu?:ChatMenu;matchNavigation?:MatchChatNavigation}){
  const {p,openAccount}=useApp();
  if(!p.account)return <>
    {matchNavigation&&<MatchChatBar navigation={matchNavigation}/>}
    <View style={s.panel}>{!matchNavigation&&<Row>{menu&&<ChatMenuButton menu={menu}/>}<Title>Chats</Title></Row>}
      <Copy>Message friends, make a call, or play a game together.</Copy><Button onPress={openAccount}>Continue to chats</Button>
    </View>
  </>;
  return <Inbox key={JSON.stringify([p.baseUrl,p.account.id])} {...{matchReactionId,initialMembers,shared,removeShared,revealSharedDraft,endedCalls,initialRoom,friend,friendCode,onCall,openInvite,readable,pickGame,fill,menu,matchNavigation}}/>;
}
export function Calls({onCall,onMessage}:{onCall:(call:Call)=>void;onMessage:(room:string)=>void}){
  const {p,openAccount}=useApp();
  if(!p.account)return <View style={s.callToolbar}><Button secondary icon={<NavigationGlyph kind="account"/>} onPress={openAccount}>{copyText('Log in')}</Button></View>;
  return <CallList key={JSON.stringify([p.baseUrl,p.account.id])} onCall={onCall} onMessage={onMessage}/>;
}

type CallRecord={outcome:'answered'|'unanswered'|'ringing'|'unknown';duration_ms?:number|null;connected?:boolean};
function useCallRecords(calls:Item[],selected:Item|null,api:ReturnType<typeof useApp>['p']['actions']['messengerRequest']){
  const known=useRef(new Map<string,CallRecord>());
  const [records,setRecords]=useState(known.current);
  const selectedKey=selected?messageKey(selected):null;
  useEffect(()=>{
    let alive=true,timer:ReturnType<typeof setTimeout>;
    async function refresh(){
      const pending=calls.filter(item=>{
        const key=messageKey(item),record=known.current.get(key);
        return key===selectedKey||!record||record.outcome==='ringing';
      });
      if(!pending.length)return;
      if(AppState.currentState==='active'&&(Platform.OS!=='web'||!document.hidden)){
        try{
          for(let i=0;i<pending.length&&alive;i+=24){
            const batch=pending.slice(i,i+24);
            const result:{calls:CallRecord[]}=await api('POST','/messenger/call-history',{
              calls:batch.map(item=>({room:item.room.id,id:item.id})),
            });
            if(!alive)return;
            const updated=new Map(known.current);
            batch.forEach((item,index)=>updated.set(messageKey(item),result.calls[index]));
            known.current=updated;
            setRecords(updated);
          }
        }catch{ /* Call history remains available while outcomes are retried. */ }
      }
      if(alive)timer=setTimeout(()=>void refresh(),5000);
    }
    void refresh();
    return()=>{alive=false;clearTimeout(timer);};
  },[api,calls,selectedKey]);
  return records;
}

function callDuration(ms:number,locale:string){
  const seconds=Math.floor(ms/1000);
  const padded=new Intl.NumberFormat(locale,{minimumIntegerDigits:2});
  const hours=Math.floor(seconds/3600),minutes=Math.floor(seconds/60)%60;
  return [hours?new Intl.NumberFormat(locale).format(hours):null,padded.format(minutes),padded.format(seconds%60)]
    .filter(part=>part!==null).join(':');
}

function CallInfo({item,me,record,close,message,start,pending}:{
  item:Item;me:string;record?:CallRecord;close:()=>void;message:()=>void;
  start:(video:boolean)=>Promise<unknown>;pending:boolean;
}){
  const {p}=useApp();
  const id=peer(item.room,me),label=name(item.room,me),outgoing=item.sender===me;
  const [profile,setProfile]=useState<{display_name:string;picture_url:string}>();
  const [showProfile,setShowProfile]=useState(false);
  useEffect(()=>{
    if(!id)return;
    let live=true;
    void p.actions.messengerRequest('GET','/users/'+encodeURIComponent(id)).then(
      ({display_name,picture_url})=>{if(live)setProfile({display_name,picture_url});},()=>{});
    return()=>{live=false;};
  },[id,p.actions]);
  const profileName=profile?.display_name||label;
  const pictureHref=profile?.picture_url||(id?p.profiles[id]?.picture_url:undefined);
  let picture:string|undefined;
  try{if(pictureHref)picture=new URL(pictureHref,p.baseUrl).href;}catch{}
  const outcome=record?.outcome;
  const status=outcome==='answered'?'Answered':outcome==='unanswered'?(outgoing?'No answer':'Missed'):
    outcome==='ringing'?'Ringing':'Outcome unavailable';
  const duration=record?.connected?copyText('In progress'):record?.duration_ms==null?
    copyText('Unavailable'):callDuration(record.duration_ms,p.locale);
  const exactTime=new Date(item.stamp).toLocaleString(p.locale,{
    weekday:'long',year:'numeric',month:'long',day:'numeric',hour:'numeric',minute:'2-digit',second:'2-digit',
  });
  return <>
    <View style={[s.callInfoBar,{borderColor:colors.border}]}>
      <ChatIcon label="Back to calls" onPress={close}><NavigationGlyph kind="back"/></ChatIcon>
      <Copy accessibilityRole="header" style={s.callInfoHeading}>{copyText('Call info')}</Copy>
    </View>
    <ScrollView style={s.fill} contentContainerStyle={s.callInfoContent}>
      <View style={s.callInfoProfile}>
        <Avatar label={profileName} picture={picture} size={96}/>
        <Title>{profileName}</Title>
      </View>
      <View style={s.callActions}>
        <Button compact secondary icon={<NavigationGlyph kind="chats" size={18}/>} onPress={message}>{copyText('Message')}</Button>
        <Button compact secondary icon={<NavigationGlyph kind="calls" size={18}/>} disabled={pending} onPress={()=>start(false)}>{copyText('Audio')}</Button>
        <Button compact secondary icon={<NavigationGlyph kind="video" size={18}/>} disabled={pending} onPress={()=>start(true)}>{copyText('Video')}</Button>
        <Button compact secondary icon={<NavigationGlyph kind="account" size={18}/>} onPress={()=>setShowProfile(true)}>{copyText('Profile')}</Button>
      </View>
      <View style={[s.callRecord,{backgroundColor:colors.surface,borderColor:colors.border}]}>
        <View style={s.callRecordHeading}>
          <NavigationGlyph kind={item.kind==='video'?'video':'calls'}/>
          <Copy style={{fontWeight:'700'}}>{copyText(summary(item))}</Copy>
        </View>
        <Copy muted>{exactTime}</Copy>
        <View style={[s.callRecordFields,{borderColor:colors.border}]}>
          <Copy>{copyText(outgoing?'Outgoing':'Incoming')}</Copy>
          <Copy style={outcome==='unanswered'?{color:colors.error}:undefined}>{copyText(status)}</Copy>
          <Copy muted style={s.callDuration}>{copyText('Duration')} · {duration}</Copy>
        </View>
      </View>
    </ScrollView>
    {showProfile&&<Dialog visible title={copyText('Profile')} onClose={()=>setShowProfile(false)}>
      <View style={s.callInfoProfile}>
        <Avatar label={profileName} picture={picture} size={72}/>
        <Title small>{profileName}</Title>
        {!id&&Object.entries(item.room.members).filter(([member])=>member!==me)
          .map(([member,displayName])=><Copy key={member}>{displayName}</Copy>)}
      </View>
    </Dialog>}
  </>;
}

function CallList({onCall,onMessage}:Parameters<typeof Calls>[0]){
  const {p,run}=useApp(),account=p.account!,me=account.canonical_user_id||account.id;
  // The Calls view needs every invitation, including several from the same room.
  const feed=useFeed('/messenger/inbox',JSON.stringify([p.baseUrl,account.id,'calls']));
  const calls=useMemo(()=>feed.page.items.filter(i=>i.kind==='audio'||i.kind==='video').reverse(),[feed.page.items]);
  const today=useToday();
  const [compose,setCompose]=useState(false);
  const [selected,setSelected]=useState<Item|null>(null);
  const records=useCallRecords(calls,selected,p.actions.messengerRequest);
  const {pending,perform}=usePendingAction();
  const start=async(video:boolean,room?:Room,recipients?:Recipients)=>{
    const api=p.actions.messengerRequest;
    const target:Room=room??await api('POST','/messenger/rooms',recipients);
    const id=randomUUID();
    await api('POST','/messenger/rooms/'+target.id,{nonce:id,kind:video?'video':'audio',text:''});
    setCompose(false);onCall({room:target.id,id,video,members:target.members});
    await feed.refresh();
  };
  return <View style={s.callsScreen}>
    {selected?<CallInfo key={messageKey(selected)} item={selected} me={me} record={records.get(messageKey(selected))}
      close={()=>setSelected(null)} message={()=>onMessage(selected.room.id)}
      start={video=>perform(()=>run(()=>start(video,selected.room)))} pending={pending}/>:<>
    <View style={s.callToolbar}>
      <Button compact secondary expanded={compose} icon={<NavigationGlyph kind={compose?'close':'plus'}/>}
        onPress={()=>setCompose(!compose)}>{copyText(compose?'Cancel':'New call')}</Button>
    </View>
    <ScrollView style={s.fill} keyboardShouldPersistTaps="handled" contentContainerStyle={s.callListContent}>
    {compose&&<RecipientPicker actions={(recipients,disabled)=><Row>
      {[false,true].map(video=><Button key={String(video)} secondary icon={<NavigationGlyph kind={video?'video':'calls'}/>}
        compact disabled={pending||disabled} onPress={()=>perform(()=>run(()=>start(video,undefined,recipients)))}>
        {copyText(video?'Video call':'Audio call')}</Button>)}
    </Row>}/>}
    {feed.error&&<Notice error>{feed.error}</Notice>}
    {!calls.length&&<Copy muted>{copyText('No recent calls')}</Copy>}
    {calls.map((item,index)=>{
      const label=name(item.room,me),outgoing=item.sender===me;
      const video=item.kind==='video',glyph=video?'video':'calls';
      const unanswered=records.get(messageKey(item))?.outcome==='unanswered';
      const status=copyText(outgoing?unanswered?'No answer':'Outgoing':unanswered?'Missed':'Incoming');
      const statusColor=unanswered?colors.error:colors.muted;
      return <View key={messageKey(item)} style={s.callRow}>
        <Avatar id={peer(item.room,me)} label={label} index={index}/>
        <View style={[s.callDetails,{borderColor:colors.border}]}>
          <View style={s.callIdentity}>
            <Copy numberOfLines={1} style={[s.conversationName,unanswered&&!outgoing&&{color:colors.error}]}>{label}</Copy>
            <View style={s.callStatus} accessible accessibilityLabel={`${status} · ${copyText(summary(item))}`}>
              <NavigationGlyph kind={outgoing?'outgoing':'incoming'} size={12} color={statusColor}/>
              <NavigationGlyph kind={glyph} size={16} color={statusColor}/>
              <Copy small style={[s.callStatusText,{color:statusColor}]}>{status}</Copy>
            </View>
          </View>
          <Copy muted small>{messageDate(item.stamp,p.locale,today,true)}</Copy>
          <Pressable accessibilityRole="button" accessibilityLabel={copyText('Call info for {name}',{name:label})}
            onPress={()=>setSelected(item)}
            style={({pressed,focused}: {pressed:boolean;focused?:boolean})=>[s.callButton,pressed&&{backgroundColor:colors.raised},
              focused&&{outlineColor:colors.blue,outlineStyle:'solid',outlineWidth:2}]}>
            <NavigationGlyph kind="callInfo" size={22} color={colors.blue}/>
          </Pressable>
        </View>
      </View>;
    })}
    {!!feed.page.older&&<Button compact secondary icon={<NavigationGlyph kind="earlier"/>} onPress={()=>run(feed.older)}>{copyText('Earlier activity')}</Button>}
    </ScrollView></>}
  </View>;
}
function Inbox({matchReactionId,initialMembers,shared,removeShared,revealSharedDraft,endedCalls,initialRoom,friend,friendCode,onCall,openInvite,readable=true,pickGame=0,fill=false,menu,matchNavigation}:Parameters<typeof Chats>[0]){
  const {p,run}=useApp(),scope=JSON.stringify([p.baseUrl,p.account!.id]);
  const me=p.account!.canonical_user_id||p.account!.id,wide=useWindowDimensions().width>=820&&!initialMembers&&!matchNavigation;
  const [room,setRoom]=useState<Room|null>(null),[openingRoster,setOpeningRoster]=useState(Boolean(initialMembers)),[compose,setCompose]=useState(false),[title,setTitle]=useState('');
  const matchRoom=useRef<string|undefined>(undefined);
  const inbox=useFeed('/messenger/inbox',scope,true,room?.id);
  const api=p.actions.messengerRequest, acceptChatInvite=p.actions.acceptChatInvite;
  const [options,setOptions]=useState<Room|null>(null);
  const muteAction=usePendingAction();
  const changeMute=async(target:Room,muted:boolean)=>{
    const updated=await api('PUT','/messenger/rooms/'+target.id+'/mute?muted='+String(muted));
    inbox.acceptSummary(updated);
  };
  const rename=async(target:Room,title:string)=>{
    const updated=await api('PATCH','/messenger/rooms/'+target.id+'/info',{title});
    inbox.acceptSummary(updated);
  };
  const currentRoom=(target:Room)=>{
    const title=inbox.page.summaries?.[target.id]?.title;
    return title===undefined?target:{...target,title};
  };
  const ownCode=p.profile?.user_code || p.account?.user_code;
  const inviteUrl = friendInviteUrl(ownCode, p.baseUrl);
  const open=useCallback(async(members:string[],group='')=>{
    const r=await api('POST','/messenger/rooms',{members,title:group});
    setRoom(r);setCompose(false);setTitle('');
  },[api]);
  useEffect(()=>{
    let live=true;
    if(initialRoom||initialMembers||friend||friendCode)void run(async()=>{
      if(initialMembers){
        const members:string[]=JSON.parse(initialMembers);
        try {
          const result=await api('POST','/messenger/rooms',{members:members.filter(id=>id!==me)});
          if(live){matchRoom.current=result.id;setRoom(result);setCompose(false);}
        } finally {
          if(live)setOpeningRoster(false);
        }
      } else if(initialRoom){
        const result=await api('GET','/messenger/rooms/'+initialRoom+'/info');
        if(live){setRoom(result);setCompose(false);}
      } else {
        const id=friendCode?(await acceptChatInvite(friendCode)).id:friend;
        if(live&&id!==me)await open([id]);
      }
    });
    return()=>{live=false;};
  },[initialMembers,initialRoom,friend,friendCode,me,open,api,acceptChatInvite,run]);
  const [importing, setImporting] = useState(false);
  const importContacts = (read: () => Promise<PhoneContact[]>) => run(async () => {
    setImporting(true);
    try {
      await p.actions.importAddressBook(read);
      setCompose(true);
    } finally {setImporting(false);}
  });
  const rosters=new Set(inbox.page.items.map(i=>Object.keys(i.room.members).sort().join(',')));
  const existing:{id:string;title:string;ids:string[];game:string}[]=[];
  for(const m of p.myMatches){
    const ids=playersOf(m),key=ids.join(',');
    if(ids.length<2||ids.length>8||!ids.includes(me)||rosters.has(key))continue;
    rosters.add(key);
    const title=m.players.filter(seat=>seat.user_id&&seat.user_id!==me).map(seat=>p.profiles[seat.user_id!]?.display_name||seat.name||'Player').join(', ');
    existing.push({id:key,ids:ids.filter(id=>id!==me),title,game:matchGameName(m,p)||'Multiplayer game'});
  }
  if(openingRoster)return <>
    {matchNavigation&&<MatchChatBar navigation={matchNavigation}/>}
    <Copy muted>{copyText('Loading…')}</Copy>
  </>;
  const activeRoom=compose?null:room;
  const conversationList=<>
      {!matchNavigation&&<Row>{menu&&!activeRoom&&<ChatMenuButton menu={menu}/>}<Title>Chats</Title></Row>}
      {!!shared?.length&&<Row><Copy>Choose a conversation for your shared items.</Copy><Button compact secondary onPress={()=>run(async()=>{await removeShared?.();})}>Discard share</Button></Row>}
      <Copy small muted>Importing saves contact names, emails and phone numbers to your BuildPlay account. You’ll be notified when a contact is found on BuildPlay.</Copy>
      {!compose && <Copy small muted>Open New chat to find your saved contacts.</Copy>}
      <Row><Button compact onPress={()=>{setCompose(!compose);setRoom(null);}}>{compose?'Inbox':'New chat'}</Button>
        {Platform.OS==='web'
          ? <GoogleContactsButton googleId={p.authConfig?.google_client_id} onImport={importContacts} busy={importing}/>
          : <Button compact secondary disabled={importing} onPress={()=>importContacts(readContacts)}>Import contacts</Button>}
        <Button compact secondary disabled={!inviteUrl} onPress={()=>inviteUrl ? run(()=>shareInvite(inviteUrl)) : undefined}>Invite friends</Button>
        {!!ownCode&&<Copy small muted>Your user code · {ownCode}</Copy>}</Row>
      {compose&&<FriendCode open={open}/>}
      {compose?<RecipientPicker actions={(recipients,disabled)=><>
        {recipients.members.length>1&&<Field label="Group name" value={title} maxLength={80} onChangeText={setTitle}/>}
        <Button disabled={disabled} onPress={()=>run(()=>open(recipients.members,recipients.members.length>1?title:''))}>Open conversation</Button>
      </>}/>:<>
        {inbox.error&&<Notice error>{inbox.error}</Notice>}
        {!existing.length&&!inbox.page.items.length&&<Copy muted>Your conversations will appear here.</Copy>}
        {[...inbox.page.items].reverse().map((i,j)=>{
          const info=inbox.page.summaries?.[i.room.id],unread=info?.unread??0;
          const checks=info?.latest===i.id&&info.sender===me?info.status:i.status;
          const label=name(currentRoom(i.room),me),call=i.kind==='audio'||i.kind==='video';
          const match=i.kind==='match'?referencedMatch(i,p.myMatches):undefined;
          const gameName=(match&&matchGameName(match,p))||i.game_name;
          const preview=(i.sender!==me&&Object.keys(i.room.members).length>2?i.room.members[i.sender]+': ':'')+(gameName?gameName+' · ':'')+(i.kind==='text'?i.text:copyText(summary(i)));
          return <Pressable key={i.room.id} accessibilityRole="button" onPress={()=>setRoom(i.room)} onLongPress={()=>setOptions(i.room)} style={[s.conversation,i.room.id===room?.id&&s.active]}>
            <Avatar id={peer(i.room,me)} label={label} index={j}/>
            <View style={s.previewColumn}><View style={s.previewLine}>
              <Copy numberOfLines={1} style={s.conversationName}>{label}</Copy>
              <Copy small style={{color:unread?'#62d999':colors.muted}}>{messageDate(i.stamp,p.locale)}</Copy>
            </View><View style={s.previewLine}>
              {i.sender===me&&<Checks status={checks}/>}
              {call&&<NavigationGlyph kind={i.kind==='video'?'video':'calls'} size={16} color={colors.muted}/>}
              <Copy muted numberOfLines={2} style={{flex:1}}>{preview}</Copy>
              {info?.muted&&<View accessible accessibilityLabel={copyText('Muted')}><NavigationGlyph kind="bellOff" size={17} color={colors.muted}/></View>}
              {unread>0&&<View accessible accessibilityLabel={copyText('{v0} unread messages',{v0:unread})} style={s.unread}>
                <Copy small style={{color:'#062416',fontWeight:'800'}}>{String(unread)}</Copy></View>}
            </View></View>
          </Pressable>;
        })}
        {existing.map((r,j)=><Pressable key={r.id} accessibilityRole="button" onPress={()=>void run(()=>open(r.ids))} style={s.thread}>
          <Avatar id={r.ids.length===1?r.ids[0]:undefined} label={r.title} index={j}/><View style={{flex:1}}><Copy style={{fontWeight:'700'}}>{r.title}</Copy><Copy muted small>{r.game}</Copy></View></Pressable>)}
        {!!inbox.page.older&&<Button compact secondary onPress={()=>run(inbox.older)}>Earlier conversations</Button>}</>}
  </>;
  return <View style={[s.layout,fill&&s.fill,wide&&s.split]}>
    {matchNavigation&&!activeRoom&&<MatchChatBar navigation={matchNavigation}/>}
    {(wide||!room||compose)&&<View style={[s.panel,fill&&s.fill,fill&&s.fullList,wide&&{width:330,flexGrow:0,flexBasis:'auto'}]}>
      {fill?<ScrollView style={s.fill} contentContainerStyle={s.listContent} keyboardShouldPersistTaps="handled">{conversationList}</ScrollView>:conversationList}
    </View>}
    {options&&<Dialog visible title={name(currentRoom(options),me)} onClose={()=>setOptions(null)}>
      <Button secondary icon={<NavigationGlyph kind="bellOff"/>} disabled={muteAction.pending} onPress={()=>muteAction.perform(()=>run(async()=>{
        await changeMute(options,!inbox.page.summaries?.[options.id]?.muted);setOptions(null);
      }))}>{copyText(inbox.page.summaries?.[options.id]?.muted?'Unmute chat':'Mute chat')}</Button>
    </Dialog>}
    {activeRoom?<Thread key={activeRoom.id} matchReactionId={activeRoom.id===matchRoom.current?matchReactionId:undefined} muted={inbox.page.summaries?.[activeRoom.id]?.muted??false}
      setMuted={muted=>changeMute(activeRoom,muted)} rename={title=>rename(activeRoom,title)} room={currentRoom(activeRoom)}
      {...{shared,removeShared,revealSharedDraft,endedCalls,me,scope,onCall,openInvite,pickGame,readable,fill,menu,matchNavigation}} back={()=>setRoom(null)} onPeople={()=>setCompose(true)}/>:
     wide&&<View style={[s.panel,s.empty]}><Title small>Choose a conversation</Title><Copy muted>Messages, calls, and shared games appear here.</Copy></View>}
  </View>;
}
const s=StyleSheet.create({
  attachmentMenu:{width:132,padding:6,gap:4,
    backgroundColor:colors.background,borderRadius:10,borderWidth:1,borderColor:colors.muted},
  callsScreen:{flex:1,minHeight:0,width:'100%',maxWidth:920,alignSelf:'center'},
  callToolbar:{alignItems:'flex-end',paddingHorizontal:16,paddingVertical:6},
  callListContent:{paddingHorizontal:16,paddingBottom:16},
  callRow:{flexDirection:'row',alignItems:'center',gap:12},
  callDetails:{flex:1,minWidth:0,flexDirection:'row',alignItems:'center',gap:8,minHeight:57,paddingVertical:6,borderBottomWidth:StyleSheet.hairlineWidth},
  callIdentity:{flex:1,minWidth:0},
  callStatus:{flexDirection:'row',alignItems:'center',gap:3},
  callStatusText:{flexShrink:1},
  callButton:{width:44,height:44,alignItems:'center',justifyContent:'center',borderRadius:22},
  callInfoBar:{flexDirection:'row',alignItems:'center',gap:12,paddingHorizontal:16,paddingVertical:6,borderBottomWidth:StyleSheet.hairlineWidth},
  callInfoHeading:{fontSize:18,fontWeight:'700'},
  callInfoContent:{paddingHorizontal:16,paddingVertical:20,gap:20},
  callInfoProfile:{alignItems:'center',gap:12},
  callActions:{flexDirection:'row',flexWrap:'wrap',justifyContent:'center',gap:8},
  callRecord:{padding:14,borderRadius:14,borderWidth:StyleSheet.hairlineWidth,gap:6},
  callRecordHeading:{flexDirection:'row',alignItems:'center',gap:8},
  callRecordFields:{flexDirection:'row',flexWrap:'wrap',gap:10,paddingTop:10,marginTop:4,borderTopWidth:StyleSheet.hairlineWidth},
  callDuration:{marginStart:'auto'},
  conversation:{flexDirection:'row',alignItems:'center',gap:12,paddingVertical:12,paddingHorizontal:4,borderBottomWidth:StyleSheet.hairlineWidth,borderColor:colors.border},
  previewColumn:{flex:1,minWidth:0,gap:4},previewLine:{flexDirection:'row',alignItems:'center',gap:5},
  conversationName:{flex:1,fontWeight:'700',fontSize:16},unread:{minWidth:22,height:22,paddingHorizontal:5,borderRadius:11,alignItems:'center',justifyContent:'center',backgroundColor:'#62d999'},
  layout:{gap:14,alignItems:'stretch'},panel:{flexGrow:1,flexShrink:1,minWidth:0,backgroundColor:colors.surface,borderWidth:1,borderColor:colors.border,borderRadius:20,padding:16,gap:14},
  fill:{flex:1,minHeight:0},
  split:{flexDirection:'row',gap:0},
  fullList:{borderRadius:0,borderWidth:0},
  threadFrame:{flexGrow:1,flexShrink:1,minWidth:0},
  chatBar:{minHeight:62,flexShrink:0,flexDirection:'row',alignItems:'center',gap:6,paddingHorizontal:8,borderBottomWidth:StyleSheet.hairlineWidth},
  chatIcon:{width:44,height:44,borderRadius:14,alignItems:'center',justifyContent:'center'},
  chatIdentity:{flex:1,minWidth:0,minHeight:44,flexDirection:'row',alignItems:'center',gap:8},
  chatName:{flex:1,fontSize:16,fontWeight:'800'},
  listContent:{gap:14},
  threadOptions:{flexGrow:0,flexShrink:1,maxHeight:'35%'},
  optionsContent:{padding:12},
  thread:{flexDirection:'row',alignItems:'center',padding:10,gap:12,borderRadius:12},active:{backgroundColor:colors.raised},
  avatar:{width:40,height:40,borderRadius:20,alignItems:'center',justifyContent:'center'},empty:{alignItems:'center',justifyContent:'center',minHeight:320},
  dateHeader:{alignSelf:'center',paddingVertical:4,
    ...(Platform.OS==='web'?{position:'sticky' as ViewStyle['position'],top:0,zIndex:1}:{})},
  datePill:{borderRadius:16,paddingHorizontal:12,paddingVertical:4,backgroundColor:colors.raised},
  dayRows:{gap:6},
  timeline:{direction:'ltr',minHeight:140,gap:8,paddingHorizontal:12,paddingVertical:8},
  fullTimeline:{flexGrow:1,justifyContent:'flex-end'},
  bubble:{minWidth:60,maxWidth:'86%',borderRadius:14,paddingHorizontal:11,paddingVertical:6,gap:2},
  mine:{alignSelf:'flex-end',backgroundColor:'#294244',borderBottomRightRadius:4},
  theirs:{alignSelf:'flex-start',backgroundColor:colors.raised,borderBottomLeftRadius:4},
  messageMeta:{alignSelf:'flex-end',minHeight:18,flexDirection:'row',alignItems:'center',gap:3},
  messageTime:{fontSize:11},
  composerBar:{flexWrap:'nowrap',gap:6,padding:8,borderTopWidth:StyleSheet.hairlineWidth},
  composer:{flex:1,minWidth:0,borderRadius:14,backgroundColor:colors.raised,padding:12,color:colors.text},section:{gap:8},
});
