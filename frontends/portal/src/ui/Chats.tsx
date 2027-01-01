import {changeChatDraft} from './chat-drafts';
import {FocusGlyph} from './FocusGlyph';
import {focusButtonLabel} from './bugControl';
import {live} from '../core/live';
import {foreground} from './useLiveUpdates';
import {manualHistoryAnchor,PagedScrollView,PageBoundary,Progressive} from './PagedScrollView';
import {AgentMark} from './AgentMark';
import {pageLabels} from './pageLabels';
import {CHAT_BAR_HEIGHT,CHAT_INBOX_WIDTH,CHAT_SPLIT_WIDTH} from './ChatViewport';
import {PageContent} from './PageLayout';
import {ApiError,portalDimensions} from '../core/api';
import {SafetyReport} from './SafetyReport';
import {AttachmentPicker} from './AttachmentPicker';
import {ANIMAL_EMOJI} from '../core/reactions';
import {isOnline} from '../platform/connectivity';
import {PhotoPaste} from './PhotoPaste';
import {ChatAttachment} from './ChatAttachment';
import {uploadFile} from '../platform/chat-share';
import {MAX_CHAT_ATTACHMENT_BYTES,type DraftItem} from '../platform/chat-share-types';
import {PlayerIdentity, PlayerName} from './PlayerIdentity';
import {PlayerMatchActivity, usePlayerInteractions} from './PlayerInteractions';
import {usePlayerProfiles} from './usePlayerProfiles';
import type {PublicAppearance} from '../core/types';
import {friendInviteUrl} from '../core/links';
import {notificationIsForChat} from '../core/notifications';
import {latestGroupMatchId,ongoingGroupMatch} from '../core/group-match';
import React,{useCallback,useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {AppState,Dimensions,Image,Linking,Platform,Pressable,ScrollView,StyleSheet,Text,TextInput,View,type ViewStyle,useWindowDimensions} from 'react-native';
import {randomUUID} from 'expo-crypto';
import {getItem,setItem} from '../platform/storage';
import {readContacts,type PhoneContact} from '../platform/contact-book';
import {RecipientPicker, type Recipients} from './RecipientPicker';
import {ContactSelection} from './ContactSelection';
import GoogleContactsButton from './GoogleContactsButton';
import {shareInvite} from '../platform/share';
import {Button,Copy,Dialog,Field,Notice,Row,Title,colors,usePendingAction} from './components';
import {NavigationGlyph} from './NavigationGlyph';
import {MenuGlyph} from './MenuGlyph';
import {copyText,unreadMessageLabel} from '../platform/i18n';
import {useApp} from './context';
import type {Call} from './CallOverlay';
import type {ChatDraft,InAppNotification,Match} from '../core/types';
import {matchGameName} from './match-game';
import {isSinglePlayerMatch} from './match-kind';
import {useReadNotifications} from './useReadNotifications';
import {followsEnd} from './useScrollAtEnd';
import {formatActivityTimestamp} from './activity-timestamp';
import {chatBubble,useChatDays,useToday} from './ChatTranscript';

type Room={id:string;title:string;members:Record<string,string>;prize?:string};
type Item={id:string;stamp:number;room:Room;sender:string;kind:'text'|'match'|'audio'|'video'|'photo'|'movie'|'file';text:string;match_event?:'joined'|'invited'|'rematch';match_id?:string;game_name?:string;pageIndex?:number;status?:'delivered'|'read'|'pending'|'sent'};
type ListSummary={room:string;unread:number;muted:boolean;latest:string|null;sender:string|null;status?:Item['status'];title?:string};
type Communication={allowed:boolean;peers:Record<string,boolean>;blocked_by_you?:string[]};
type Page={communication?:Communication;summaries?:Record<string,ListSummary>;items:Item[];older:number|null;room?:Room};
// Older join records use the server's deterministic UUIDv5. Client invites used UUIDv4.
const joinedMatch=(i:Item)=>i.kind==='match'&&(i.match_event?i.match_event==='joined':i.id[14]==='5');
const summary=(i:Item)=>i.kind==='text'?i.text:i.kind==='photo'?'Photo':i.kind==='movie'?'Video':i.kind==='file'?i.text:i.match_event==='rematch'?'Rematch':joinedMatch(i)?'Joined the game':i.kind==='match'?'Game invitation':i.kind==='video'?'Video call':'Audio call';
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
    let alive=true,busy:Promise<void>|undefined,cursor=0,statusCursor=0,summaryCursor=-1;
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
      // The authenticated prize thread can contain a one-time claim code.
      if(!inbox&&(state.room?.prize||state.items.some(item=>item.room.prize)))return;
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
        const communication=next.communication??{allowed:true,peers:{}};
        if(initialized && JSON.stringify(communication)===JSON.stringify(state.communication) && next.items.length===0 && !changes.size && !Object.keys(next.summaries?.rooms??{}).length && !next.summaries?.more){setError('');return;}
        const items=merge([...state.items,...pageItems(next)]).map(item=>item.sender===(p.account?.canonical_user_id||p.account?.id)&&changes.has(item.id)&&item.status!=='read'?{...item,status:changes.get(item.id)}:item);
        statusCursor=next.receipts?.items.at(-1)?.stamp??statusCursor;
        summaryCursor=next.summaries?.cursor??summaryCursor;
        state={items,communication,summaries:{...state.summaries,...next.summaries?.rooms},room:next.room??state.room,older:initialized?state.older:next.older};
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
        state=isOnline()?{...saved.state,communication:undefined}:saved.state;cursor=saved.cursor;statusCursor=saved.statusCursor??0;summaryCursor=saved.summaryCursor??-1;
        initialized=true;setPage(state);
      }catch{}
    })();
    const sync=()=>busy??(busy=restored.then(()=>alive?update():undefined).catch(e=>{if(alive)setError(isOnline()?e.message:'');}).finally(()=>{busy=undefined;}));
    refresh.current=sync;
    let loadingOlder:Promise<void>|undefined;
    history.current=()=>loadingOlder??(loadingOlder=(async()=>{
      if(!alive||!state.older)return;
      const previous=await api('GET',path+'?before='+state.older+(inbox?'&summary_after='+summaryCursor:''));
      if(!alive)return;
      if(previous.older!==null&&previous.older>=state.older)throw new Error('Invalid history cursor');
      await delivered(previous.items);
      if(!alive)return;
      state={...state,summaries:{...state.summaries,...previous.summaries?.rooms},
        older:previous.older,items:merge([...pageItems(previous),...state.items])};
      setPage(state);void persist();
    })().finally(()=>{loadingOlder=undefined;}));
    const stop = live.poll(['chat'], async () => {
      if (!foreground()) return;
      if (busy) await busy;
      if (alive) await sync();
    }, inbox ? 4000 : 2000);
    return () => {alive=false;stop();};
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
type ShareProps={matchReactionId?:string;shared?:DraftItem[];removeShared?:(id?:string)=>Promise<void>;revealSharedDraft?:()=>void;endedCalls?:ReadonlySet<string>};
function FriendCode({open}:{open:(ids:string[])=>Promise<void>}){
  const {p,run}=useApp(),api=p.actions.messengerRequest;
  const [code,setCode]=useState(''),[error,setError]=useState('');
  const [person,setPerson]=useState<(PublicAppearance & {id:string;display_name:string})|null>(null);
  const {pending,perform}=usePendingAction();
  useEffect(()=>{
    if(!/^[a-z]{4,128}$/.test(code))return;
    let active=true;
    const timer=setTimeout(()=>void api('GET','/friends/'+code).then(result=>{
      if(active)setPerson(result);
    },err=>{if(active)setError(err.message);}),200);
    return ()=>{active=false;clearTimeout(timer);};
  },[api,code]);
  const startChat=()=>perform(()=>run(async()=>{
    const friend=await api('PUT','/friends/'+code);await open([friend.id]);
  }));
  return <View style={{gap:8}}><Field label={copyText('Friend’s user code')} placeholder={copyText('Friend’s user code')} autoCapitalize="none" autoCorrect={false} maxLength={128}
    value={code} onChangeText={value=>{setPerson(null);setError('');setCode(value.trim().toLowerCase());}}/>
    {!!error&&<Notice error>{error}</Notice>}
    {person&&<Row>
      <Pressable style={{flex:1}} accessibilityRole="button" accessibilityLabel={person.display_name} disabled={pending} onPress={startChat}>
        <PlayerIdentity profilePress={false} profile={person} label={person.display_name} presence={person.id}/>
      </Pressable>
      <Button compact disabled={pending} onPress={startChat}>{copyText('Start chat')}</Button></Row>}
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
  return uri?<Image source={{uri}} accessibilityLabel={copyText('Photo attachment preview')} resizeMode="contain" style={size}/>:<View style={size}/>;
}
type ChatGame = {id:string;name:string;allowed_player_counts?:number[];supported_match_kinds?:string[]};
const chatGameLimit=12;
const canPlayInChat=(game:ChatGame)=>(game.supported_match_kinds?.includes('multiplayer')??true)
  && (game.allowed_player_counts?.some(count=>count>=2)??true);

type ChatMenu = {open:()=>void;onForward?:()=>boolean;expanded:boolean;count?:number;onVisibilityChange?:(visible:boolean)=>void};
type MatchChatNavigation = {
  close:()=>void;actions:React.ReactNode;room?:string;
  compact:boolean;fullscreen:boolean;toggleFullscreen:()=>void;
};

function ChatIcon({label,children,onPress,expanded,hint}: {label:string;hint?:string;children:React.ReactNode;onPress:()=>void|Promise<unknown>;expanded?:boolean}){
  const {pending,perform}=usePendingAction();
  return <Pressable accessibilityRole="button" accessibilityLabel={copyText(label)} accessibilityHint={hint}
    accessibilityState={{expanded,disabled:pending}} disabled={pending} onPress={()=>perform(onPress)}
    style={({pressed,focused}: {pressed:boolean;focused?:boolean})=>[s.chatIcon,{backgroundColor:pressed?colors.border:colors.raised},
      pending&&{opacity:0.5},focused&&{outlineColor:colors.blue,outlineStyle:'solid',outlineWidth:2}]}>
    {children}
  </Pressable>;
}

function ChatMenuButton({menu}:{menu:ChatMenu}){
  // Only a full-screen conversation replaces the shared toolbar.
  const {onVisibilityChange}=menu;
  useLayoutEffect(()=>{
    onVisibilityChange?.(true);
    return ()=>onVisibilityChange?.(false);
  },[onVisibilityChange]);
  return <ChatIcon label={copyText('Menu')} onPress={menu.open} expanded={menu.expanded} hint={menu.count?String(menu.count):undefined}><MenuGlyph count={menu.count}/></ChatIcon>;
}

function MatchChatClose({close}:{close:()=>void}){
  return <ChatIcon label={copyText('Close')} onPress={close}><NavigationGlyph kind="close"/></ChatIcon>;
}

function MatchChatFullscreen({navigation}:{navigation:MatchChatNavigation}){
  return <ChatIcon label={focusButtonLabel(navigation.fullscreen)} onPress={navigation.toggleFullscreen}>
    <FocusGlyph focused={navigation.fullscreen}/>
  </ChatIcon>;
}

function MatchChatBar({navigation}:{navigation:MatchChatNavigation}){
  return <View style={[s.chatBar,!navigation.fullscreen&&s.dockedBar,{backgroundColor:colors.surface,borderColor:colors.border}]} testID="chat-bar">
    <MatchChatClose close={navigation.close}/>
    <View style={{flex:1}}/>
    <MatchChatFullscreen navigation={navigation}/>
  </View>;
}

function PinnedGroupMatch({room,latestCard,readable,navigation}:{
  room:string;latestCard?:Item;readable:boolean;navigation?:MatchChatNavigation;
}){
  const {p,openMatch,run}=useApp();
  const [match,setMatch]=useState<Match|null>();
  const selected=useRef(p.selectedMatch);
  selected.current=p.selectedMatch;
  const request=p.actions.messengerRequest;
  const latestCardId=latestCard?.match_id;
  useEffect(()=>{
    if(!readable)return;
    let current=true, id:string|null|undefined, finished=false;
    const stop=live.poll(['matches','board'],async()=>{
      if(!foreground()||finished)return;
      try {
        if(id===undefined)id=await latestGroupMatchId(request,room,()=>current);
        if(!current)return;
        if(!id){setMatch(null);finished=true;return;}
        const board=selected.current;
        const latest:Match=board?.id===id?board:await request('GET','/matches/'+encodeURIComponent(id));
        if(!current)return;
        setMatch(latest);
        finished=latest.status==='over';
      } catch(error) {
        if(current&&error instanceof ApiError&&error.status===404){
          setMatch(null);finished=true;
        }
      }
    },10_000,0,250);
    return ()=>{current=false;stop();};
  },[room,latestCardId,readable,request,p.accountGeneration]);
  const pinned=match&&match.id===p.selectedMatch?.id?p.selectedMatch
    :match===undefined&&navigation?.room===room?p.selectedMatch:match;
  if(!ongoingGroupMatch(pinned))return null;
  const game=matchGameName(pinned,p)||(latestCardId===pinned.id?latestCard?.game_name:undefined);
  const openLabel=copyText('Open match');
  return <View style={[s.pinnedMatch,{backgroundColor:colors.surface,borderColor:colors.border}]}>
    <Button testID="chat-pinned-match" compact secondary icon={<NavigationGlyph kind="games"/>}
      label={game?openLabel+' · '+game:openLabel} onPress={()=>{
        if(navigation&&p.selectedMatch?.id===pinned.id)navigation.close();
        else void run(()=>openMatch(pinned.id));
      }}>{game||openLabel}</Button>
  </View>;
}

function Thread({onPreview,onPageBack,matchReactionId,shared,removeShared,revealSharedDraft,endedCalls,room,me,scope,readable,onCall,openInvite,back,onPeople,pickGame,muted,setMuted,rename,draft,setDraft,fill,menu,matchNavigation}:ShareProps & {onPreview:(item:Item)=>void;fill:boolean;muted:boolean;setMuted:(muted:boolean)=>Promise<void>;rename:(title:string,expectedTitle:string)=>Promise<void>;draft:string;setDraft:React.Dispatch<React.SetStateAction<string>>;readable:boolean;pickGame:number;room:Room;me:string;scope:string;onCall:(v:Call)=>void;openInvite:(code:string)=>Promise<void>;back:()=>void;onPageBack?:()=>boolean;onPeople:()=>void;menu?:ChatMenu;matchNavigation?:MatchChatNavigation}){
  const {p,run,openMatch,notify,callGame,openPlayerUrl,openAgent,setReadableChatRoom}=useApp();
  const interactions=usePlayerInteractions();
  const waitingForCallPlayer=callGame?.room===room.id&&!callGame.ready;
  const path='/messenger/rooms/'+room.id, feed=useFeed(path,scope);
  // Only use messages from the room feed. An optimistic draft can still
  // fail to send and its local clock may be ahead of the server.
  const latest=feed.page.items.at(-1);
  useEffect(()=>{
    if(latest?.sender===me&&latest.room.id===room.id)onPreview(latest);
  },[latest,me,room.id,onPreview]);
  const {height:windowHeight,width:windowWidth}=useWindowDimensions();
  const communication=feed.page.communication;
  const canChat=communication?.allowed===true;
  const compactMatchChat=matchNavigation?.compact;
  const dockedMatchChat=matchNavigation?.fullscreen===false;
  const consentAction=usePendingAction();
  const changeConsent=(peer:string,allowed:boolean)=>consentAction.perform(()=>run(async()=>{
    await p.actions.messengerRequest('PUT',path+'/consent',{peer,allowed});
    await feed.refresh();
  }));
  const transcript=useRef<React.ComponentRef<typeof ScrollView>>(null),viewport=useRef<React.ComponentRef<typeof View>>(null);
  const scroll=useRef({nearBottom:true,y:0,height:0,viewportHeight:0,first:''});
  const prefetched=useRef<number|null>(null);
  const preloadHistory=()=>{
    const cursor=feed.page.older;
    if(!cursor||cursor===prefetched.current)return;
    // The top sentinel briefly intersects on mount before scrollToEnd.
    // While following the newest bubble, measure from the intended bottom.
    // The browser can deliver the intersection before the resize callback.
    const view=Platform.OS==='web'?transcript.current as unknown as HTMLElement|null:null;
    const {height,viewportHeight,nearBottom,y}=scroll.current;
    const visible=view?.clientHeight??viewportHeight;
    const total=view?.scrollHeight??height;
    if(!visible||!total||(nearBottom?total-visible:y)>320)return;
    prefetched.current=cursor;
    void run(feed.older);
  };
  const followSentMessage=useRef<string|null>(null);
  const sendAndFollow=async(id:string,deliver:()=>Promise<void>)=>{
    scroll.current.nearBottom=true;
    followSentMessage.current=id;
    try{await deliver();}
    catch(error){
      if(followSentMessage.current===id)followSentMessage.current=null;
      throw error;
    }
  };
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
  const [games,setGames]=useState(false),[query,setQuery]=useState('');
  const [results,setResults]=useState<ChatGame[]>([]);
  useEffect(()=>{if(pickGame)setGames(true);},[pickGame]);
  const muteAction=usePendingAction();
  const [settings,setSettings]=useState(false);
  const [groupEdit,setGroupEdit]=useState<{base:string;value:string}>();
  const renameAction=usePendingAction();
  const blockAction=usePendingAction();
  const group=isGroup(room), currentTitle=room.title||'';
  const groupName=groupEdit?.value??currentTitle;
  const conflictingTitle=!!groupEdit&&groupEdit.base!==currentTitle;
  const showSettings=()=>{setGroupEdit(undefined);setSettings(true);};
  const consentButton=(id:string,granted:boolean)=><Button compact secondary={granted} disabled={consentAction.pending}
    onPress={()=>changeConsent(id,!granted)}>{granted?copyText('Turn off chat'):copyText('Allow chat')}</Button>;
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
    if(!canChat||!draft.trim())return;
    return sendText(()=>run(async()=>{
      const id=randomUUID(),value=draft;
      await sendAndFollow(id,()=>p.actions.queueChat(room.id,id,value));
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
  const mediaAction=usePendingAction();
  const queued=[...(shared??[]),...picked];
  const removeItem=async(item:DraftItem)=>{
    if(shared?.some(row=>row.id===item.id))await removeShared?.(item.id);
    else setPicked(rows=>rows.filter(row=>row.id!==item.id));
  };
  const sendItem=(item:DraftItem)=>{
    // The system share sheet and retry button bypass sendAttachments.
    // Follow the new bubble even when the sender was reading older messages.
    return sendAndFollow(item.id,()=>deliverItem(item));
  };
  const deliverItem=async(item:DraftItem)=>{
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
      const result=await uploadFile(url,{...portalDimensions(),'X-User-Id':account.id,'X-User-Password':account.password,'Content-Type':item.mime||'application/octet-stream'},item);
      if(!result.ok)throw new Error('Could not send attachment ('+result.status+').');
    }
    await removeItem(item);await feed.refresh();
  };
  const sendAttachments=async(attachments:Omit<DraftItem,'id'>[])=>{
    for(const attachment of attachments){
      const item={...attachment,id:randomUUID()};
      await run(async()=>{
        try{await sendItem(item);}
        catch(error){
          setPicked(rows=>[...rows,item]);
          throw error;
        }
      });
    }
  };
  const [outgoing,setOutgoing]=useState<Item[]>([]);
  const bubbles=useRef(new Map<string,React.ComponentRef<typeof View>>());
  const seen=useRef(new Set<string>());
  // Report the mounted thread, including match chat. A requested room may still be loading.
  useLayoutEffect(()=>{
    if(!readable||!setReadableChatRoom)return;
    setReadableChatRoom(room.id);
    return ()=>setReadableChatRoom('');
  },[readable,room.id,setReadableChatRoom]);
  const roomNotification=useCallback((item:InAppNotification)=>
    notificationIsForChat(item,room.id,p.baseUrl),[p.baseUrl,room.id]);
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
        if(messages.length&&p.attentionCounts?.chats)void p.actions.refreshAttentionCounts().catch(()=>{});
      }
    };
    const poll=async()=>{try{await check();}catch{}finally{if(live)timer=setTimeout(poll,1200);}};
    void poll();
    return()=>{live=false;clearTimeout(timer);};
  },[feed.page.items,me,p.actions,p.attentionCounts?.chats,room.id,readable]);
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
  const profileFor=usePlayerProfiles(Object.keys(room.members),true);
  const direct=peer(room,me),profile=profileFor(direct);
  const heading=profile?.display_name||name(room,me);
  // Both transcript sources use myMatches summaries. Resolve the full board
  // by ID just as the Matches screen does, including pending local turns.
  const renderMatchEvent=(item:Item)=>{
    const match=referencedMatch(item,p.myMatches);
    const title=(match&&matchGameName(match,p))||item.game_name||copyText('Multiplayer game');
    const played=joinedMatch(item)||item.match_event==='rematch';
    const id=match?.id||(played?item.match_id:undefined);
    return <View style={{gap:4}}>
      <Copy small>{copyText(summary(item))}</Copy>
      <Button compact secondary onPress={()=>run(()=>id?openMatch(id):openInvite(item.text))}>
        {title} · {copyText(played||match?'Open match':'Open game invitation')}
      </Button>
    </View>;
  };
  // On native the bubble's layout event can precede the scroll view's
  // updated content bounds. Let that layout commit before following the send.
  const revealSentMessage=(id:string)=>{
    if(followSentMessage.current!==id)return;
    const reveal=()=>{
      if(followSentMessage.current!==id)return;
      followSentMessage.current=null;
      scroll.current.nearBottom=true;
      transcript.current?.scrollToEnd({animated:false});
    };
    if(Platform.OS==='web')reveal();
    else requestAnimationFrame(reveal);
  };
  const renderRow=(row:TranscriptRow,showTime:boolean)=>{
    const time=showTime?formatActivityTimestamp(row.stamp,p.locale,{style:'time'}):'';
    if(row.kind==='match')return <View style={chatBubble(false)}>
      {!!time&&<Copy small muted>{time}</Copy>}
      <Button compact secondary onPress={()=>run(()=>openMatch(row.match.id))}>
        {matchGameName(row.match,p)||copyText('Multiplayer game')} · {copyText('Open match')}
      </Button>
    </View>;
    if(row.kind==='draft'){
      const item=row.draft;
      return <View style={chatBubble(true)} onLayout={item.id===followSentMessage.current?()=>revealSentMessage(item.id):undefined}>
        <Copy selectable>{item.text}</Copy>
        <Copy small muted>{item.error||copyText(p.network?'Sending…':'Saved locally · waiting to sync')}</Copy>
        {!!item.error&&<Button compact secondary onPress={()=>run(()=>p.actions.removeChatDraft(item.id))}>{copyText('Remove')}</Button>}
      </View>;
    }
    const i=row.item;
    const own=i.sender===me||p.profile?.replaced_user_ids?.includes(i.sender),sender=profileFor(i.sender);
    const message=i.kind==='text'&&i.text.split(/(https?:\/\/[^\s]+)/gi).map((part,index)=>/^https?:\/\//i.test(part)
      ? <Text accessibilityRole="link" key={index} onPress={()=>run(()=>Platform.OS!=='web'&&openPlayerUrl?openPlayerUrl(part):Linking.openURL(part))} style={{textDecorationLine:'underline'}}>{part}</Text>
      : part);
    return <View collapsable={false} onLayout={own&&i.id===followSentMessage.current?()=>revealSentMessage(i.id):undefined}
      ref={view=>{if(view)bubbles.current.set(messageKey(i),view);else bubbles.current.delete(messageKey(i));}} style={chatBubble(own)}>
        {group&&!own&&<PlayerName singleLine profile={sender} label={sender?.display_name||room.members[i.sender]||i.room.members[i.sender]}
          style={{fontSize:13,...(!sender?.name_color&&!sender?.name_effect&&{color:colors.blue})}}/>}
        {['photo','movie','file'].includes(i.kind)?<ChatAttachment name={i.text} kind={i.kind} url={p.baseUrl+path+'/attachments/'+encodeURIComponent(i.sender)+'/'+i.id}/>:
        i.kind==='text'?<Copy selectable style={{writingDirection:'auto',textAlign:'auto'}}>
          {Platform.OS==='web'?<span dir="auto" style={{display:'block',textAlign:'start',overflowWrap:'anywhere'}}>{message}</span>:message}
        </Copy>:i.kind==='match'?renderMatchEvent(i):
        <View style={{gap:4}}><Row><NavigationGlyph kind={i.kind==='video'?'video':'calls'} size={18}/>
          <Copy>{copyText(own?'Outgoing':'Incoming')} · {copyText(summary(i))}</Copy></Row>
          {canChat&&(Date.now()-i.stamp<180000&&!endedCalls?.has(room.id+'/'+i.id)?<Button compact secondary onPress={()=>onCall({room:room.id,id:i.id,video:i.kind==='video',members:room.members})}>{copyText('Join call')}</Button>:
            <Button compact secondary onPress={()=>run(()=>send(i.kind))}>{copyText('Call again')}</Button>)}</View>}
        {(time||(own&&i.status!=='pending'))&&<View style={s.messageMeta}>
          {!!time&&<Copy muted style={s.messageTime}>{time}</Copy>}{own&&<Checks status={i.status}/>}
        </View>}
      </View>;
  };

  const days=useChatDays(timeline,p.locale,renderRow);
  const gameOptions=<View style={s.section}><Row>
        <View style={{flex:1,minWidth:0}}><Field label={copyText('Find a game')} value={query} onChangeText={setQuery}/></View>
        <Button compact secondary onPress={()=>setGames(false)}>{copyText('Done')}</Button>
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
  const attachmentDrafts=queued.map(item=>{
    // A failed browser pick with immutable invalid bytes needs replacing.
    // Keep network failures retryable and let incoming shares explain errors on send.
    const replace=!!item.file&&!item.uri&&picked.includes(item)&&
      (item.file.size===0||item.file.size>MAX_CHAT_ATTACHMENT_BYTES);
    return <View key={item.id} style={s.section}>
      {!replace&&item.mime?.startsWith('image/')&&<DraftPhoto item={item}/>}
      <Copy numberOfLines={3}>{item.text||item.name}</Copy><Row>
        <Button compact testID="chat-send-attachment" disabled={replace||mediaAction.pending} onPress={()=>mediaAction.perform(()=>run(()=>sendItem(item)))}>Send to {heading}</Button>
        <Button compact secondary disabled={mediaAction.pending} onPress={()=>run(()=>removeItem(item))}>{copyText('Remove')}</Button>
      </Row>
    </View>;
  });

  const emojiPicker=<Row>{ANIMAL_EMOJI.map(emoji=><Button compact secondary key={emoji}
    disabled={sendingText||reactionBlocked} onPress={()=>chooseAnimal(emoji)}>{emoji}</Button>)}</Row>;
  const composerBarStyle = [
    s.composerBar,
    ...(dockedMatchChat ? [s.dockedComposer] : []),
    {backgroundColor:colors.surface,borderColor:colors.border},
  ];
  return <View style={[s.threadFrame,fill&&s.fill,{backgroundColor:colors.background}]}>
    <View style={[s.chatBar,dockedMatchChat&&s.dockedBar,(windowWidth<410||compactMatchChat)&&{gap:1,paddingHorizontal:2},{backgroundColor:colors.surface,borderColor:colors.border}]} testID="chat-bar">
      {matchNavigation?<MatchChatClose close={matchNavigation.close}/>
        :menu?<><ChatMenuButton menu={menu}/><ChatIcon label={pageLabels.back()} onPress={()=>{if(!onPageBack?.())back();}}><NavigationGlyph kind="back"/></ChatIcon>
          {menu.onForward&&<ChatIcon label={pageLabels.forward()} onPress={()=>{menu.onForward?.();}}><NavigationGlyph kind="forward"/></ChatIcon>}</>
        :<ChatIcon label={copyText('Chats')} onPress={back}><NavigationGlyph kind="back"/></ChatIcon>}
      <Pressable accessibilityRole="button" accessibilityLabel={heading} accessibilityHint={copyText('Conversation options')}
        accessibilityState={{expanded:settings}} style={s.chatIdentity}
        onPress={showSettings}>
        <PlayerIdentity profile={profile} label={heading} presence={direct} profilePress={false} singleLine
          style={{flex:1}} nameStyle={{fontWeight:'800'}}/>
        {muted&&<NavigationGlyph kind="bellOff" color={colors.muted} size={16}/>}
      </Pressable>
      {!room.prize&&!compactMatchChat&&(menu||matchNavigation)&&openAgent&&<ChatIcon label={copyText('Personal agent')} onPress={()=>openAgent(room.id)}><AgentMark/></ChatIcon>}
      {canChat&&!compactMatchChat&&<><ChatIcon label={copyText('Audio call')} onPress={()=>run(()=>send('audio'))}><NavigationGlyph kind="calls"/></ChatIcon>
      <ChatIcon label={copyText('Video call')} onPress={()=>run(()=>send('video'))}><NavigationGlyph kind="video"/></ChatIcon></>}
      {matchNavigation&&<MatchChatFullscreen navigation={matchNavigation}/>}
      <ChatIcon label={copyText('Conversation options')} expanded={settings} onPress={showSettings}>
        <Text style={{fontWeight:'800',color:colors.text,fontSize:18}}>•••</Text>
      </ChatIcon>
    </View>
    {/* Keep the transcript tall enough to read when the composer can open the emoji tray. */}
    {!canChat&&matchNavigation?.actions}
    <Dialog visible={settings} title={heading} onClose={()=>setSettings(false)}>
      {settings&&direct&&<PlayerMatchActivity id={direct} onOpen={()=>setSettings(false)}/>}
      <Row>
        {(menu||matchNavigation)&&<Button compact secondary onPress={()=>{setSettings(false);back();}}>{copyText('Chats')}</Button>}
        {compactMatchChat&&openAgent&&<Button compact secondary icon={<AgentMark/>} onPress={()=>{setSettings(false);openAgent(room.id);}}>{copyText('Personal agent')}</Button>}
        {compactMatchChat&&canChat&&<>
          <Button compact secondary icon={<NavigationGlyph kind="calls"/>} onPress={()=>{setSettings(false);void run(()=>send('audio'));}}>{copyText('Audio call')}</Button>
          <Button compact secondary icon={<NavigationGlyph kind="video"/>} onPress={()=>{setSettings(false);void run(()=>send('video'));}}>{copyText('Video call')}</Button>
        </>}
        <Button compact secondary icon={<NavigationGlyph kind="games" size={18}/>} onPress={()=>{setSettings(false);setGames(true);}}>{copyText('Play')}</Button>
        <Button secondary compact icon={<NavigationGlyph kind={muted?'notifications':'bellOff'} size={18}/>} disabled={muteAction.pending}
          onPress={()=>muteAction.perform(()=>run(()=>setMuted(!muted)))}>{copyText(muted?'Unmute chat':'Mute chat')}</Button>
      </Row>
      {group&&canChat&&<View style={s.section}>
        <Field label={copyText('Group name')} value={groupName} maxLength={80} onChangeText={value=>
          setGroupEdit(previous=>value===currentTitle?undefined:{base:previous?.base??currentTitle,value})}/>
        {conflictingTitle&&<Notice error>{copyText('The group name changed. Reopen conversation options and try again.')}</Notice>}
        <Button compact secondary disabled={renameAction.pending||!groupEdit||conflictingTitle||!groupName.trim()||groupName.trim()===currentTitle}
          onPress={()=>renameAction.perform(()=>run(async()=>{
            if(!groupEdit||conflictingTitle)return;
            await rename(groupEdit.value.trim(),groupEdit.base);
            setGroupEdit(undefined);
          }))}>{copyText('Save group name')}</Button>
      </View>}
      <Title small>{copyText('Participants')}</Title>
      {!!Object.keys(communication?.peers??{}).length&&<Copy small muted>{copyText('Random opponents must both agree to messages, attachments and calls.')}</Copy>}
      {Object.entries(room.members).map(([id,label])=>{
        const blocked=communication?.blocked_by_you?.includes(id)??false;
        return <Row key={id} testID="chat-participant">
        <PlayerIdentity presence={id} profile={profileFor(id)} label={profileFor(id)?.display_name||label}
          style={windowWidth<480?{width:'100%'}:{flex:1,minWidth:116}}/>
        {communication&&id in communication.peers&&consentButton(id,communication.peers[id])}
        {id!==me&&<SafetyReport reference={room.id} player={id}/>}
        {id!==me&&<Button compact secondary disabled={!communication||!p.network||blockAction.pending}
          onPress={()=>blockAction.perform(()=>run(async()=>{
            if(interactions)await interactions.block(id,!blocked);
            else await p.actions.messengerRequest('PUT','/messenger/blocks/'+encodeURIComponent(id)+(blocked?'?blocked=false':''));
            await feed.refresh();
            if(!blocked){setSettings(false);onPeople();}
          }))}>{copyText(blocked?'Unblock':'Block')}</Button>}</Row>;
      })}
    </Dialog>
    {games&&(fill?<ScrollView style={s.threadOptions} contentContainerStyle={s.optionsContent} keyboardShouldPersistTaps="handled">{gameOptions}</ScrollView>:gameOptions)}
    {feed.error&&<Notice error>{feed.error}</Notice>}
    {days.header}
    <View ref={viewport} collapsable={false} style={fill?s.fill:{maxHeight:Math.max(120,Math.floor(windowHeight*0.40))}}>
    <PagedScrollView ref={transcript} testID="chat-transcript" style={[manualHistoryAnchor,fill&&s.fill]} contentContainerStyle={[s.timeline,fill&&s.fullTimeline]}
      nestedScrollEnabled keyboardShouldPersistTaps="handled" scrollEventThrottle={16}
      onScrollBeginDrag={()=>{followSentMessage.current=null;}}
      onLayout={({nativeEvent})=>{
        scroll.current.viewportHeight=nativeEvent.layout.height;
        if(scroll.current.nearBottom)transcript.current?.scrollToEnd({animated:false});
      }}
      onScroll={({nativeEvent})=>{
        scroll.current.nearBottom=followsEnd(nativeEvent,scroll.current.y,scroll.current.nearBottom);
        scroll.current.y=nativeEvent.contentOffset.y;
        days.onScroll(nativeEvent.contentOffset.y);
        if(!scroll.current.nearBottom&&scroll.current.y<=320)preloadHistory();
      }} onContentSizeChange={(_width,height)=>{
        const previous=scroll.current,first=timeline[0]?.key;
        if(previous.nearBottom)transcript.current?.scrollToEnd({animated:false});
        else if(previous.first&&first!==previous.first&&timeline.some(row=>row.key===previous.first)){
          transcript.current?.scrollTo({y:previous.y+height-previous.height,animated:false});
        }
        previous.height=height;previous.first=first||'';
      }}>
      {!!feed.page.older&&<PageBoundary key={feed.page.older} load={preloadHistory}>
        <Button compact secondary onPress={()=>run(feed.older)}>{copyText('Earlier messages')}</Button>
      </PageBoundary>}
      {canChat&&!feed.error&&!timeline.length&&<Copy muted>{copyText('Send the first message or invite the group to a game.')}</Copy>}
      {days.content}
    </PagedScrollView></View>
    {communication&&!canChat&&<View style={[s.section,s.consentBar]}>
      <Copy small muted>{copyText('Random opponents must both agree to messages, attachments and calls.')}</Copy>
      <Row>
        {group?<Button secondary compact onPress={showSettings}>{copyText('Participants')}</Button>:
          direct&&<>
            {communication.peers[direct]&&<Copy small muted>{copyText('Waiting for the other player')}</Copy>}
            {consentButton(direct,communication.peers[direct])}
          </>}
        {!!matchReactionId&&<Button compact secondary label={copyText('Emoji')} expanded={animalsOpen}
          onPress={()=>setAnimalsOpen(!animalsOpen)}>☺</Button>}
      </Row>
    </View>}
    {canChat&&(fill?!!queued.length&&<ScrollView style={s.threadOptions} contentContainerStyle={s.section} keyboardShouldPersistTaps="handled">{attachmentDrafts}</ScrollView>:attachmentDrafts)}
    {(canChat||!!matchReactionId)&&animalsOpen&&(dockedMatchChat||matchNavigation?.actions?
      <ScrollView style={s.threadOptions} keyboardShouldPersistTaps="handled">
        {canChat&&matchNavigation?.actions}
        {emojiPicker}
      </ScrollView>:emojiPicker)}
    {/* A failed first read leaves permission unknown. Keep the draft visible
        without mounting any send, attachment or paste actions until recovery. */}
    {!communication&&!!feed.error&&<Row style={composerBarStyle}>
      <TextInput accessibilityLabel={copyText('Message')} placeholder={copyText('Message')} placeholderTextColor={colors.muted}
        style={s.composer} value={draft} editable={false} accessibilityState={{disabled:true}}/>
    </Row>}
    {canChat&&<Row style={composerBarStyle}>
      <AttachmentPicker onPick={sendAttachments} action={mediaAction}/>
      <PhotoPaste onError={()=>notify('Could not paste this photo. Choose a photo of 32 MB or less.')}
        onPhoto={photo=>{void sendAttachments([photo]);}}>
        <TextInput accessibilityLabel={copyText('Message')} placeholder={copyText('Message')} placeholderTextColor={colors.muted} style={s.composer}
        value={draft} maxLength={2000} onChangeText={setDraft} returnKeyType="send"
        {...(Platform.OS==='web'?{blurOnSubmit:false}:{submitBehavior:'submit' as const})}
        onSubmitEditing={submitDraft}/></PhotoPaste>
      <Button compact secondary label={copyText('Emoji')} expanded={animalsOpen} onPress={()=>setAnimalsOpen(!animalsOpen)}>☺</Button>
      <Button compact label={copyText('Send')} disabled={sendingText||!draft.trim()} onPress={submitDraft}>➤</Button></Row>}
    {group&&<PinnedGroupMatch room={room.id} latestCard={feed.page.items.filter(item=>item.kind==='match').at(-1)} readable={readable} navigation={matchNavigation}/>}
    {/* Wait until the conversation and the shared draft are both laid out. */}
    {!!shared?.length&&(feed.page.room||feed.error)&&
      <View collapsable={false} onLayout={onSharedDraftLayout}/>}
  </View>;
}

export function Chats({roomDrafts,updateDraft,onRoomChange,onPageBack,matchReactionId,initialMembers,shared,removeShared,revealSharedDraft,endedCalls,initialRoom,friend,friendCode,onCall,openInvite,readable=true,pickGame=0,fill=false,menu,matchNavigation}:ShareProps & {roomDrafts?:Record<string,string>;updateDraft?:(roomId:string,change:React.SetStateAction<string>)=>void;onRoomChange?:(id:string)=>void;onPageBack?:()=>boolean;fill?:boolean;initialMembers?:string;readable?:boolean;pickGame?:number;initialRoom:string;friend:string;friendCode:string;onCall:(v:Call)=>void;openInvite:(v:string)=>Promise<void>;menu?:ChatMenu;matchNavigation?:MatchChatNavigation}){
  const {p,openAccount}=useApp();
  if(!p.account){
    const signIn=<>
      <Copy>{copyText('Message friends, make a call, or play a game together.')}</Copy>
      <Button onPress={openAccount}>{copyText('Continue to chats')}</Button>
    </>;
    return matchNavigation ? <><MatchChatBar navigation={matchNavigation}/><View style={s.panel}>{signIn}</View></>
      : <PageContent page="chats">{signIn}</PageContent>;
  }
  return <Inbox key={JSON.stringify([p.baseUrl,p.account.id])} {...{roomDrafts,updateDraft,onRoomChange,onPageBack,matchReactionId,initialMembers,shared,removeShared,revealSharedDraft,endedCalls,initialRoom,friend,friendCode,onCall,openInvite,readable,pickGame,fill,menu,matchNavigation}}/>;
}
export function Calls({onCall,onMessage,readable}:{onCall:(call:Call)=>void;onMessage:(room:string)=>void;readable:boolean}){
  const {p,openAccount}=useApp();
  if(!p.account)return <PageContent page="calls"><Button secondary icon={<NavigationGlyph kind="account"/>} onPress={openAccount}>{copyText('Log in')}</Button></PageContent>;
  return <CallList key={JSON.stringify([p.baseUrl,p.account.id])} readable={readable} onCall={onCall} onMessage={onMessage}/>;
}

type CallRecord={outcome:'answered'|'unanswered'|'ringing'|'unknown';duration_ms?:number|null;connected?:boolean};
function useCallRecords(calls:Item[],selected:Item|null,readable:boolean){
  const {p}=useApp();
  const api=p.actions.messengerRequest;
  const known=useRef(new Map<string,CallRecord>());
  const [records,setRecords]=useState(known.current);
  const selectedKey=selected?messageKey(selected):null;
  useEffect(()=>{
    if(!readable)return;
    let alive=true;
    async function refresh(){
      const pending=calls.filter(item=>{
        const key=messageKey(item),record=known.current.get(key);
        return selectedKey?key===selectedKey:!record||record.outcome==='ringing';
      });
      if(!pending.length)return;
      if(AppState.currentState==='active'&&(Platform.OS!=='web'||!document.hidden)){
        try{
          for(let i=0;i<pending.length&&alive;i+=24){
            const batch=pending.slice(i,i+24);
            const result:{calls:CallRecord[]}=await api('POST','/messenger/call-history',{
              mark_seen:true,
              calls:batch.map(item=>({room:item.room.id,id:item.id})),
            });
            if(!alive)return;
            const updated=new Map(known.current);
            batch.forEach((item,index)=>updated.set(messageKey(item),result.calls[index]));
            known.current=updated;
            setRecords(updated);
          }
          if(p.attentionCounts?.calls&&pending.some(item=>known.current.get(messageKey(item))?.outcome==='unanswered')){
            void p.actions.refreshAttentionCounts().catch(()=>{});
          }
        }catch{ /* Call history remains available while outcomes are retried. */ }
      }
    }
    const stop=live.poll(['calls'],refresh,5000);
    return()=>{alive=false;stop();};
  },[api,calls,selectedKey,readable,p.actions,p.attentionCounts?.calls]);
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
  const profileFor=usePlayerProfiles(Object.keys(item.room.members),true);
  const interactions=usePlayerInteractions();
  const [showProfile,setShowProfile]=useState(false);
  const profile=profileFor(id),profileName=profile?.display_name||label;
  function openProfile(){
    // Direct callers use the same refreshed public profile as the history row.
    // A group call has no single player, so keep its member list here.
    if(id&&interactions)interactions.open({id,name:profileName,appearance:profile,index:0});
    else setShowProfile(true);
  }
  const outcome=record?.outcome;
  const status=outcome==='answered'?'Answered':outcome==='unanswered'?(outgoing?'No answer':'Missed'):
    outcome==='ringing'?'Ringing':'Outcome unavailable';
  const duration=record?.connected?copyText('In progress'):record?.duration_ms==null?
    copyText('Unavailable'):callDuration(record.duration_ms,p.locale);
  return <>
    <View style={[s.callInfoBar,{borderColor:colors.border}]}>
      <ChatIcon label={copyText('Back to calls')} onPress={close}><NavigationGlyph kind="back"/></ChatIcon>
      <Copy accessibilityRole="header" style={s.callInfoHeading}>{copyText('Call info')}</Copy>
    </View>
    <ScrollView style={s.fill} contentContainerStyle={s.callInfoContent}>
      <PlayerIdentity stacked profile={profile} label={profileName} size={96} nameStyle={{fontSize:26}}/>
      <View style={s.callActions}>
        <Button compact secondary icon={<NavigationGlyph kind="chats" size={18}/>} onPress={message}>{copyText('Message')}</Button>
        <Button compact secondary icon={<NavigationGlyph kind="calls" size={18}/>} disabled={pending} onPress={()=>start(false)}>{copyText('Audio')}</Button>
        <Button compact secondary icon={<NavigationGlyph kind="video" size={18}/>} disabled={pending} onPress={()=>start(true)}>{copyText('Video')}</Button>
        <Button compact secondary icon={<NavigationGlyph kind="account" size={18}/>} onPress={openProfile}>{copyText('Profile')}</Button>
      </View>
      <View style={[s.callRecord,{backgroundColor:colors.surface,borderColor:colors.border}]}>
        <View style={s.callRecordHeading}>
          <NavigationGlyph kind={item.kind==='video'?'video':'calls'}/>
          <Copy style={{fontWeight:'700'}}>{copyText(summary(item))}</Copy>
        </View>
        <Copy muted>{formatActivityTimestamp(item.stamp,p.locale,{style:'call-detail'})}</Copy>
        <View style={[s.callRecordFields,{borderColor:colors.border}]}>
          <Copy>{copyText(outgoing?'Outgoing':'Incoming')}</Copy>
          <Copy style={outcome==='unanswered'?{color:colors.error}:undefined}>{copyText(status)}</Copy>
          <Copy muted style={s.callDuration}>{copyText('Duration')} · {duration}</Copy>
        </View>
      </View>
    </ScrollView>
    {showProfile&&<Dialog visible title={copyText('Profile')} onClose={()=>setShowProfile(false)}>
      <PlayerIdentity stacked profile={profile} label={profileName} size={72} nameStyle={{fontSize:21}}/>
      {id&&<PlayerMatchActivity id={id} onOpen={()=>setShowProfile(false)}/>}
      {!id&&Object.entries(item.room.members).filter(([member])=>member!==me)
        .map(([member,displayName])=><PlayerIdentity key={member} profile={profileFor(member)}
          label={profileFor(member)?.display_name||displayName} presence={member}/>)}
    </Dialog>}
  </>;
}

function CallList({onCall,onMessage,readable}:Parameters<typeof Calls>[0]){
  const {p,run}=useApp(),account=p.account!,me=account.canonical_user_id||account.id;
  // The Calls view needs every invitation, including several from the same room.
  const feed=useFeed('/messenger/inbox',JSON.stringify([p.baseUrl,account.id,'calls']));
  const calls=useMemo(()=>feed.page.items.filter(i=>i.kind==='audio'||i.kind==='video').reverse(),[feed.page.items]);
  const today=useToday();
  const [compose,setCompose]=useState(false);
  const [selected,setSelected]=useState<Item|null>(null);
  const profileFor=usePlayerProfiles(selected?[]:calls.map(item=>peer(item.room,me)));
  const records=useCallRecords(calls,selected,readable);
  const {pending,perform}=usePendingAction();
  const start=async(video:boolean,room?:Room,recipients?:Recipients)=>{
    const api=p.actions.messengerRequest;
    const target:Room=room??await api('POST','/messenger/rooms',recipients);
    const id=randomUUID();
    const path='/messenger/rooms/'+target.id;
    try{
      await api('POST',path,{nonce:id,kind:video?'video':'audio',text:''});
    }catch(error){
      // A redial can outlive consent. Offer the same controls as direct chat.
      if(error instanceof ApiError&&error.status===403&&error.detail==='Conversation unavailable'){
        const page=await api('GET',path);
        if(page.communication?.allowed===false){onMessage(target.id);return;}
      }
      throw error;
    }
    setCompose(false);onCall({room:target.id,id,video,members:target.members});
    await feed.refresh();
  };
  if(selected)return <View style={s.fill}>
    <CallInfo key={messageKey(selected)} item={selected} me={me} record={records.get(messageKey(selected))}
      close={()=>setSelected(null)} message={()=>onMessage(selected.room.id)}
      start={video=>perform(()=>run(()=>start(video,selected.room)))} pending={pending}/>
  </View>;
  return <PagedScrollView style={s.fill} keyboardShouldPersistTaps="handled">
    <PageContent page="calls">
      <Row>
        <Button compact secondary expanded={compose} icon={<NavigationGlyph kind={compose?'close':'plus'}/>}
          onPress={()=>setCompose(!compose)}>{copyText(compose?'Cancel':'New call')}</Button>
      </Row>
      <View>
        {compose&&<RecipientPicker actions={(recipients,disabled)=><Row>
          {[false,true].map(video=><Button key={String(video)} secondary icon={<NavigationGlyph kind={video?'video':'calls'}/>}
            compact disabled={pending||disabled} onPress={()=>perform(()=>run(()=>start(video,undefined,recipients)))}>
            {copyText(video?'Video call':'Audio call')}</Button>)}
        </Row>}/>}
        {feed.error&&<Notice error>{feed.error}</Notice>}
        {!feed.error&&!calls.length&&<Copy muted>{copyText('No recent calls')}</Copy>}
        <Progressive items={calls} render={(item,index)=>{
          const id=peer(item.room,me),profile=profileFor(id);
          const label=profile?.display_name||name(item.room,me),outgoing=item.sender===me;
          const video=item.kind==='video',glyph=video?'video':'calls';
          const unanswered=records.get(messageKey(item))?.outcome==='unanswered';
          const status=copyText(outgoing?unanswered?'No answer':'Outgoing':unanswered?'Missed':'Incoming');
          const statusColor=unanswered?colors.error:colors.muted;
          return <View key={messageKey(item)} style={s.callRow}>
            <View style={[s.callDetails,{borderColor:colors.border}]}>
              <PlayerIdentity presence={id} label={label} profile={profile} index={index} style={{flex:1}} singleLine
                nameStyle={unanswered&&!outgoing&&!profile?.name_color&&!profile?.name_effect?{color:colors.error}:undefined}>
                <View style={s.callStatus} accessible accessibilityLabel={`${status} · ${copyText(summary(item))}`}>
                  <NavigationGlyph kind={outgoing?'outgoing':'incoming'} size={12} color={statusColor}/>
                  <NavigationGlyph kind={glyph} size={16} color={statusColor}/>
                  <Copy small style={[s.callStatusText,{color:statusColor}]}>{status}</Copy>
                </View>
              </PlayerIdentity>
              <Copy muted small>{formatActivityTimestamp(item.stamp,p.locale,{today})}</Copy>
              <Pressable accessibilityRole="button" accessibilityLabel={copyText('Call info for {name}',{name:label})}
                onPress={()=>setSelected(item)}
                style={({pressed,focused}: {pressed:boolean;focused?:boolean})=>[s.callButton,pressed&&{backgroundColor:colors.raised},
                  focused&&{outlineColor:colors.blue,outlineStyle:'solid',outlineWidth:2}]}>
                <NavigationGlyph kind="callInfo" size={22} color={colors.blue}/>
              </Pressable>
            </View>
          </View>;
        }}/>
        {/* A message-only page must not start a sweep of the entire inbox. */}
        {!!feed.page.older&&<PageBoundary key={calls.length} load={()=>run(feed.older)}><Button compact secondary icon={<NavigationGlyph kind="earlier"/>} onPress={()=>run(feed.older)}>{copyText('Earlier activity')}</Button></PageBoundary>}
      </View>
    </PageContent>
  </PagedScrollView>;
}
function Inbox({roomDrafts,updateDraft,onRoomChange,onPageBack,matchReactionId,initialMembers,shared,removeShared,revealSharedDraft,endedCalls,initialRoom,friend,friendCode,onCall,openInvite,readable=true,pickGame=0,fill=false,menu,matchNavigation}:Parameters<typeof Chats>[0]){
  const {p,run,navigate}=useApp(),scope=JSON.stringify([p.baseUrl,p.account!.id]);
  const me=p.account!.canonical_user_id||p.account!.id;
  const {width}=useWindowDimensions();
  const wide=width>=CHAT_SPLIT_WIDTH&&!initialMembers&&!matchNavigation;
  const [room,setRoom]=useState<Room|null>(null),[openingRoster,setOpeningRoster]=useState(Boolean(initialMembers)),[compose,setCompose]=useState(false),[title,setTitle]=useState('');
  const [reactionsOpen,setReactionsOpen]=useState(false);
  const matchRoom=useRef<string|undefined>(undefined);
  const inbox=useFeed('/messenger/inbox',scope,true,room?.id);
  // The inbox polls separately and can still show the previous message
  // after the room has confirmed an upload. Keep the overlay out of the
  // paging cache and let the inbox own receipts as soon as it catches up.
  const [confirmed,setConfirmed]=useState<Item|null>(null);
  const previews=useMemo(()=>{
    const rows=inbox.page.items;
    if(!confirmed)return rows;
    const previous=rows.find(item=>item.room.id===confirmed.room.id);
    if(!previous||previous.stamp>=confirmed.stamp)return rows;
    return recent([...rows,confirmed]);
  },[inbox.page.items,confirmed]);
  const api=p.actions.messengerRequest, acceptChatInvite=p.actions.acceptChatInvite;
  const [options,setOptions]=useState<Room|null>(null);
  const [standaloneDrafts,setStandaloneDrafts]=useState<Record<string,string>>({});
  const muteAction=usePendingAction();
  const changeMute=async(target:Room,muted:boolean)=>{
    const updated=await api('PUT','/messenger/rooms/'+target.id+'/mute?muted='+String(muted));
    inbox.acceptSummary(updated);
  };
  const rename=async(target:Room,title:string,expectedTitle:string)=>{
    const updated=await api('PATCH','/messenger/rooms/'+target.id+'/info',{title,expected_title:expectedTitle});
    inbox.acceptSummary(updated);
  };
  const currentRoom=(target:Room)=>{
    const title=inbox.page.summaries?.[target.id]?.title;
    return title===undefined?target:{...target,title};
  };
  const ownCode=p.profile?.user_code || p.account?.user_code;
  const inviteUrl = friendInviteUrl(ownCode, p.baseUrl);
  const open=useCallback(async(members:string[],group='',record=true)=>{
    const r=await api('POST','/messenger/rooms',{members,title:group});
    setRoom(r);setCompose(false);setTitle('');
    if(record)onRoomChange?.(r.id);
  },[api,onRoomChange]);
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
        const id=friendCode?await acceptChatInvite(friendCode):friend;
        if(live&&id&&id!==me)await open([id],'',false);
      }
    });
    return()=>{live=false;};
  },[initialMembers,initialRoom,friend,friendCode,me,open,api,acceptChatInvite,run]);
  const [importing, setImporting] = useState(false);
  const [contacts,setContacts]=useState<PhoneContact[]|null>(null);
  const [confirmDelete,setConfirmDelete]=useState(false);
  const [contactsDeleted,setContactsDeleted]=useState(false);
  const importContacts = (read: () => Promise<PhoneContact[]>) => run(async () => {
    setImporting(true);
    try {
      setContactsDeleted(false);
      setContacts(await read());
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
  const profileFor=usePlayerProfiles(compose||(!wide&&room)?[]:[
    ...inbox.page.items.map(item=>peer(item.room,me)),
    ...existing.map(r=>r.ids.length===1?r.ids[0]:undefined),
  ]);
  if(openingRoster)return <>
    {matchNavigation&&<MatchChatBar navigation={matchNavigation}/>}
    <Copy muted>{copyText('Loading…')}</Copy>
  </>;
  const activeRoom=compose?null:room;
  const missed=p.attentionCounts?.calls??0;
  const conversationList=<View style={s.listContent}>
      <Row>
        <Button compact icon={<NavigationGlyph kind={compose?'chevronDown':'plus'} size={18} color={colors.ink}/>} onPress={()=>{setCompose(!compose);setRoom(null);if(room)onRoomChange?.('');}}>{compose?copyText('Inbox'):copyText('New chat')}</Button>
        {!compose&&p.presentation?.menu.includes('calls')!==false&&<>
        <Button testID="chat-calls" compact secondary icon={<NavigationGlyph kind="calls" size={18}/>}
          onPress={()=>navigate('calls')}>{pageLabels.calls()}</Button>
        {missed>0&&<Copy>{missed} · {copyText('Missed')}</Copy>}
        </>}
      </Row>
      {!compose&&matchNavigation?.actions&&<>
        <Row><Button compact secondary label={copyText('Emoji')} expanded={reactionsOpen} onPress={()=>setReactionsOpen(!reactionsOpen)}>☺</Button></Row>
        {reactionsOpen&&matchNavigation.actions}
      </>}
      {!!shared?.length&&<Row><Copy>{copyText('Choose a conversation for your shared items.')}</Copy><Button compact secondary onPress={()=>run(async()=>{await removeShared?.();})}>{copyText('Discard share')}</Button></Row>}
      {(Platform.OS!=='web'||!!p.authConfig?.google_client_id)&&<Copy small muted>{copyText("Importing saves contact names, emails and phone numbers to your BuildPlay account. You’ll be notified when a contact is found on BuildPlay.")}</Copy>}
      {!compose && <Copy small muted>{copyText('Open New chat to find your saved contacts.')}</Copy>}
      <Row>
        {Platform.OS==='web'
          ? <GoogleContactsButton googleId={p.authConfig?.google_client_id} onImport={importContacts} busy={importing}/>
          : <Button compact secondary disabled={importing} onPress={()=>importContacts(readContacts)}>{copyText('Import contacts')}</Button>}
        <Button compact secondary disabled={!inviteUrl} onPress={()=>inviteUrl ? run(()=>shareInvite(inviteUrl)) : undefined}>{copyText('Invite friends')}</Button>
        {!!ownCode&&<Copy small muted>{copyText('Your user code · {code}',{code:ownCode})}</Copy>}</Row>
      {compose&&<Button compact secondary disabled={importing} onPress={()=>setConfirmDelete(true)}>{copyText('Delete imported contacts')}</Button>}
      {contactsDeleted&&<Notice role="status">{copyText('Imported contacts deleted.')}</Notice>}
      {compose&&<FriendCode open={open}/>}
      {compose?<RecipientPicker actions={(recipients,disabled)=><>
        {recipients.members.length>1&&<Field label={copyText('Group name')} value={title} maxLength={80} onChangeText={setTitle}/>}
        {recipients.members.length>0&&<Button disabled={disabled} onPress={()=>run(()=>open(recipients.members,recipients.members.length>1?title:''))}>{copyText('Open conversation')}</Button>}
      </>}/>:<>
        {inbox.error&&<Notice error>{inbox.error}</Notice>}
        {!inbox.error&&!existing.length&&!inbox.page.items.length&&<Copy muted>{copyText('Your conversations will appear here.')}</Copy>}
        <Progressive items={[...previews].reverse()} render={(i,j)=>{
          const info=inbox.page.summaries?.[i.room.id],unread=info?.unread??0;
          const checks=info?.latest===i.id&&info.sender===me?info.status:i.status;
          const id=peer(i.room,me),profile=profileFor(id);
          const label=profile?.display_name||name(currentRoom(i.room),me),call=i.kind==='audio'||i.kind==='video';
          const match=i.kind==='match'?referencedMatch(i,p.myMatches):undefined;
          const gameName=(match&&matchGameName(match,p))||i.game_name;
          const preview=(i.sender!==me&&Object.keys(i.room.members).length>2?i.room.members[i.sender]+': ':'')+(gameName?gameName+' · ':'')+(i.kind==='text'?i.text:copyText(summary(i)));
          return <Pressable key={i.room.id} accessibilityRole="button" onPress={()=>{setRoom(i.room);onRoomChange?.(i.room.id);}} onLongPress={()=>setOptions(i.room)} style={[s.conversation,i.room.id===room?.id&&s.active]}>
            <PlayerIdentity presence={id} profilePress={false} profile={profile} label={label} index={j} singleLine style={{flex:1}}
              trailing={<Copy small style={{color:unread?'#62d999':colors.muted}}>{formatActivityTimestamp(i.stamp,p.locale)}</Copy>}>
              <View style={s.previewLine}>
                {i.sender===me&&<Checks status={checks}/>}
                {call&&<NavigationGlyph kind={i.kind==='video'?'video':'calls'} size={16} color={colors.muted}/>}
                <Copy muted numberOfLines={2} style={{flex:1}}>{preview}</Copy>
                {info?.muted&&<View accessible accessibilityLabel={copyText('Muted')}><NavigationGlyph kind="bellOff" size={17} color={colors.muted}/></View>}
                {unread>0&&<View accessible accessibilityLabel={unreadMessageLabel(unread)} style={s.unread}>
                  <Copy small style={{color:'#062416',fontWeight:'800'}}>{String(unread)}</Copy></View>}
              </View>
            </PlayerIdentity>
          </Pressable>;
        }}/>
        {/* A page of duplicates leaves the same boundary mounted. A new
            approach or the button can continue without draining one busy room. */}
        {!!inbox.page.older&&<PageBoundary key={inbox.page.items.length} load={()=>run(inbox.older)}>
          <Button compact secondary onPress={()=>run(inbox.older)}>{copyText('Earlier conversations')}</Button>
        </PageBoundary>}
        <Progressive items={existing} render={(r,j)=>{
          const id=r.ids.length===1?r.ids[0]:undefined,profile=profileFor(id);
          return <Pressable key={r.id} accessibilityRole="button" onPress={()=>void run(()=>open(r.ids))} style={s.thread}>
            <PlayerIdentity presence={id} profilePress={false} profile={profile} label={profile?.display_name||r.title} index={j} style={{flex:1}}>
              <Copy muted small>{r.game}</Copy>
            </PlayerIdentity>
          </Pressable>;
        }}/>
      </>}
  </View>;
  const list=matchNavigation ? conversationList : <PageContent page="chats">{conversationList}</PageContent>;
  return <View testID="chat-layout" style={[s.layout,fill&&s.fill,wide&&s.split]}>
    {matchNavigation&&!activeRoom&&<MatchChatBar navigation={matchNavigation}/>}
    {(wide||!room||compose)&&<View style={[fill&&s.fill,matchNavigation&&{padding:16},wide&&{flexBasis:CHAT_INBOX_WIDTH,flexGrow:0,flexShrink:0}]}>
      {fill?<PagedScrollView style={s.fill} keyboardShouldPersistTaps="handled">{list}</PagedScrollView>:list}
    </View>}
    {contacts&&<ContactSelection rows={contacts} busy={importing} close={()=>setContacts(null)}
      save={book=>run(async()=>{
        setImporting(true);
        try{
          await p.actions.importAddressBook(book);
          setContacts(null);
          setCompose(true);
        }finally{setImporting(false);}
      })}/>}
    {confirmDelete&&<Dialog visible title={copyText('Delete imported contacts')} onClose={importing?undefined:()=>setConfirmDelete(false)}>
      <Copy>{copyText('Remove all imported contacts from your BuildPlay account? Your phone, Google contacts and chats will stay unchanged.')}</Copy>
      <Row>
        <Button secondary disabled={importing} onPress={()=>setConfirmDelete(false)}>{copyText('Cancel')}</Button>
        <Button danger disabled={importing} onPress={()=>run(async()=>{
          setImporting(true);
          try{
            await p.actions.deleteAddressBook();
            setConfirmDelete(false);
            setContactsDeleted(true);
          }finally{setImporting(false);}
        })}>{copyText('Delete all imported contacts')}</Button>
      </Row>
    </Dialog>}
    {options&&<Dialog visible title={name(currentRoom(options),me)} onClose={()=>setOptions(null)}>
      <Button secondary icon={<NavigationGlyph kind={inbox.page.summaries?.[options.id]?.muted?'notifications':'bellOff'}/>} disabled={muteAction.pending} onPress={()=>muteAction.perform(()=>run(async()=>{
        await changeMute(options,!inbox.page.summaries?.[options.id]?.muted);setOptions(null);
      }))}>{copyText(inbox.page.summaries?.[options.id]?.muted?'Unmute chat':'Mute chat')}</Button>
    </Dialog>}
    {activeRoom?<Thread key={activeRoom.id} onPreview={setConfirmed} matchReactionId={activeRoom.id===matchRoom.current?matchReactionId:undefined} muted={inbox.page.summaries?.[activeRoom.id]?.muted??false}
      setMuted={muted=>changeMute(activeRoom,muted)} rename={(title,expected)=>rename(activeRoom,title,expected)} room={currentRoom(activeRoom)}
      draft={(updateDraft?roomDrafts:standaloneDrafts)?.[activeRoom.id]??''} setDraft={value=>{
        if(updateDraft)updateDraft(activeRoom.id,value);
        else setStandaloneDrafts(previous=>changeChatDraft(previous,activeRoom.id,value));
      }}
      {...{shared,removeShared,revealSharedDraft,endedCalls,me,scope,onCall,openInvite,pickGame,readable,fill,menu,matchNavigation}} back={()=>{setRoom(null);onRoomChange?.('');}} onPageBack={onPageBack} onPeople={()=>setCompose(true)}/>:
     wide&&<View style={[s.panel,s.empty]}><Title small>{copyText('Choose a conversation')}</Title><Copy muted>{copyText('Messages, calls, and shared games appear here.')}</Copy></View>}
  </View>;
}
const s=StyleSheet.create({
  callRow:{flexDirection:'row',alignItems:'center',gap:12},
  callDetails:{flex:1,minWidth:0,flexDirection:'row',alignItems:'center',gap:8,minHeight:57,paddingVertical:6,borderBottomWidth:StyleSheet.hairlineWidth},
  callStatus:{flexDirection:'row',alignItems:'center',gap:3},
  callStatusText:{flexShrink:1},
  callButton:{width:44,height:44,alignItems:'center',justifyContent:'center',borderRadius:22},
  callInfoBar:{flexDirection:'row',alignItems:'center',gap:12,paddingHorizontal:16,paddingVertical:6,borderBottomWidth:StyleSheet.hairlineWidth},
  callInfoHeading:{fontSize:18,fontWeight:'700'},
  callInfoContent:{paddingHorizontal:16,paddingVertical:20,gap:20},
  callActions:{flexDirection:'row',flexWrap:'wrap',justifyContent:'center',gap:8},
  callRecord:{padding:14,borderRadius:14,borderWidth:StyleSheet.hairlineWidth,gap:6},
  callRecordHeading:{flexDirection:'row',alignItems:'center',gap:8},
  callRecordFields:{flexDirection:'row',flexWrap:'wrap',gap:10,paddingTop:10,marginTop:4,borderTopWidth:StyleSheet.hairlineWidth},
  callDuration:{marginStart:'auto'},
  conversation:{flexDirection:'row',alignItems:'center',gap:12,paddingVertical:12,paddingHorizontal:4,borderBottomWidth:StyleSheet.hairlineWidth,borderColor:colors.border},
  previewLine:{flexDirection:'row',alignItems:'center',gap:5},
  unread:{minWidth:22,height:22,paddingHorizontal:5,borderRadius:11,alignItems:'center',justifyContent:'center',backgroundColor:'#62d999'},
  // Allow scrolling in chat while leaving pinch gestures to the game board.
  layout:{gap:14,alignItems:'stretch',...(Platform.OS==='web'?{touchAction:'pan-x pan-y'}:{})} as ViewStyle,
  panel:{flexGrow:1,flexShrink:1,minWidth:0,backgroundColor:colors.surface,borderWidth:1,borderColor:colors.border,borderRadius:20,padding:16,gap:14},
  fill:{flex:1,minHeight:0},
  split:{flexDirection:'row',gap:0},
  threadFrame:{flexGrow:1,flexShrink:1,minWidth:0},
  chatBar:{minHeight:CHAT_BAR_HEIGHT,flexShrink:0,flexDirection:'row',alignItems:'center',gap:6,paddingHorizontal:8,borderBottomWidth:StyleSheet.hairlineWidth},
  dockedBar:{minHeight:48},
  chatIcon:{width:44,height:44,borderRadius:14,alignItems:'center',justifyContent:'center'},
  chatIdentity:{flex:1,minWidth:0,minHeight:44,flexDirection:'row',alignItems:'center',gap:8},
  listContent:{gap:14},
  threadOptions:{flexGrow:0,flexShrink:1,maxHeight:'35%'},
  optionsContent:{padding:12},
  thread:{flexDirection:'row',alignItems:'center',padding:10,gap:12,borderRadius:12},active:{backgroundColor:colors.raised},
  empty:{alignItems:'center',justifyContent:'center',minHeight:320},
  timeline:{direction:'ltr',minHeight:140,gap:8,paddingHorizontal:12,paddingVertical:8},
  fullTimeline:{flexGrow:1,justifyContent:'flex-end'},
  messageMeta:{alignSelf:'flex-end',minHeight:18,flexDirection:'row',alignItems:'center',gap:3},
  messageTime:{fontSize:11},
  consentBar:{paddingHorizontal:12,paddingVertical:10,backgroundColor:colors.surface,borderTopWidth:StyleSheet.hairlineWidth,borderTopColor:colors.border},
  composerBar:{flexWrap:'nowrap',gap:6,padding:8,borderTopWidth:StyleSheet.hairlineWidth},
  pinnedMatch:{flexShrink:0,paddingHorizontal:8,paddingVertical:4,borderTopWidth:StyleSheet.hairlineWidth},
  dockedComposer:{paddingVertical:4},
  composer:{flex:1,minWidth:0,width:'100%',borderRadius:14,backgroundColor:colors.raised,padding:12,color:colors.text,
    // Smaller text makes iPhone browsers zoom on focus, pushing Send off screen.
    ...(Platform.OS==='web'?{fontSize:16}:{})},
  section:{gap:8},
});
