import type {ComputerDifficulty} from '../core/computer-difficulty';
import {ComputerDifficultyChoices} from './ComputerDifficulty';
import {PassAndPlayNames} from './PassAndPlay';
import React,{useEffect,useRef,useState} from 'react';
import {Pressable,ScrollView,View,useWindowDimensions} from 'react-native';
import {randomUUID} from 'expo-crypto';
import {portal} from '../core';
import {accountConsents,reportScope} from '../core/bug-report-outbox';
import {copyText,playerCountLabel} from '../platform/i18n';
import {AgentMark} from './AgentMark';
import {BugGlyph} from './BugGlyph';
import {openAgentReplyReport} from './bugControl';
import {chatBubble,useChatDays} from './ChatTranscript';
import {formatActivityTimestamp} from './activity-timestamp';
import {Button,Copy,Dialog,Field,Notice,Row,colors} from './components';
import {useApp,type Portal,type Screen} from './context';

type Suggestion={kind:string;id:string;token:string;text?:string;label?:string;count?:number;players?:number;minutes?:number;interval?:number};
type Conversation={history:{role:string;text:string;stamp?:number}[];busy:boolean;version:string|null;action:Suggestion|null};
const navigation=['page','game','match','chat'];
const labels:Record<string,string>={direct:'Send message',computer:'Play against the computer',pass:'Pass and play',multiplayer:'Multiplayer',web:'Search the web',send:'Send message',move:'Play move',save:'Add to favorites',unsave:'Remove from favorites',remind:'Set reminder',cancel:'Stop reminder'};

function context(p:Portal,screen:string,room:string,rankedDailyChallenge:boolean){
  const m=screen==='match'&&!p.selectedMatch?.tournament_id&&!p.selectedMatch?.awaitingHandoff&&p.replayIndex===null?p.selectedMatch:null,g=p.game;
  const board=m?{id:m.id,game_id:m.game_id,move_count:m.move_count,status:m.status,
    turn:m.turn_of_player_indices,players:m.players.map(({user_id,player_index})=>({user_id,player_index})),
    state:m.state,move_schema:g?.game_schemas?.move}:undefined;
  const data={screen,room:room||undefined,locale:p.locale,game:p.selectedGameId,
    ranked_daily_challenge:rankedDailyChallenge||undefined,
    favorites:p.savedGames.slice(0,20).map(game=>game.id),
    title:g?.name,description:g?.description?.slice(0,2000),board};
  if(JSON.stringify(data).length>32000&&board)board.move_schema=undefined;
  if(JSON.stringify(data).length>32000&&board)board.state=undefined;
  return JSON.stringify(data);
}

export function AgentTeaser({open}:{open:()=>void}){
  return <Pressable accessibilityRole="button" testID="agent-teaser" onPress={open}
    style={({pressed})=>({flexDirection:'row',alignItems:'center',gap:12,padding:14,borderRadius:16,
      backgroundColor:pressed?colors.raised:colors.surface,borderWidth:1,borderColor:colors.border})}>
    <AgentMark size={44}/>
    <View style={{flex:1,gap:3}}>
      <Copy style={{fontWeight:'800',color:colors.purple}}>{copyText('What should we play?')}</Copy>
      <Copy small>{copyText('Chat with your personal agent to find games you’ll like and explore BuildPlay.')}</Copy>
    </View>
    <Copy style={{fontSize:24,color:colors.purple}}>›</Copy>
  </Pressable>;
}

export function PersonalAgent({discovery,screen,room,close,openChat}:{
  discovery:boolean;screen:string;room:string;close:()=>void;openChat:(id:string)=>void;
}){
  const {p,navigate,openGame,openMatch,showSelectedMatch}=useApp();
  const rankedDailyChallenge=screen==='match'&&!!p.selectedMatch?.dailySeed?.ranked;
  const key=reportScope(p.baseUrl,p.account!.id);
  const client=accountConsents(p.baseUrl,p.account)!;
  const permitted=async()=>!!(await client.read()).agent?.startsWith('allow:');
  const [allowed,setAllowed]=useState<boolean|null>(null),[draft,setDraft]=useState('');
  const [state,update]=useState<Conversation|null>(null),[error,setError]=useState(''),[status,setStatus]=useState('');
  const [working,setWorking]=useState(false);
  const scroll=useRef<React.ComponentRef<typeof ScrollView>>(null),active=useRef(true),submitted=useRef<string|null>(null);
  const {height}=useWindowDimensions();
  const request=p.actions.messengerRequest;
  const current=()=>active.current&&portal.getSnapshot().account?.id===p.account?.id&&portal.getSnapshot().baseUrl===p.baseUrl;
  const fail=(e:unknown)=>setError(e instanceof Error?e.message:copyText('Please try again.'));
  useEffect(()=>{
    active.current=true;
    return ()=>{active.current=false;};
  },[key]);
  useEffect(()=>{
    if(allowed!==null||error)return;
    let cancelled=false;
    void permitted().then(value=>{if(!cancelled&&current())setAllowed(value);},
      e=>{if(!cancelled&&current())fail(e);});
    return ()=>{cancelled=true;};
  },[key,allowed,error]);
  async function decide(action:Suggestion,accept:boolean,computerDifficulty?:ComputerDifficulty,names?:string[]){
    setWorking(true);setError('');
    try{
      await request('POST','/personal-agent/decision',{token:action.token,accept});
      if(!current())return;
      update(old=>old&&({...old,action:null}));
      if(!accept)return;
      const {id,kind}=action;
      if(kind==='web'){
        if(!await permitted()){setAllowed(false);return;}
        if(!current())return;
        update(await request('POST','/personal-agent',{message:action.text,consent:true,web:true}));
        return;
      }
      if(navigation.includes(kind)){
        close();
        if(kind==='game')await openGame(id);
        else if(kind==='match')await openMatch(id);
        else if(kind==='chat')openChat(id);
        else navigate(id as Screen);
        return;
      }
      if(kind==='move'){
        const live=portal.getSnapshot();
        if(screen!=='match'||live.selectedMatch?.awaitingHandoff||live.selectedMatch?.id!==id||live.selectedMatch.move_count!==action.count||live.replayIndex!==null)
          throw new Error(copyText('Return to the live board and ask for a new move.'));
        await p.actions.submitMove(JSON.parse(action.text!));
        close();return;
      }
      if(kind==='computer'||kind==='pass'||kind==='multiplayer'){
        const players=action.players!;
        const match=kind==='multiplayer'
          ?await p.actions.createMatch({game_id:id,match_kind:'multiplayer',target_player_count:players,bet_per_player:0})
          :await p.actions.startPractice(id,{humans:kind==='pass'?players:1,computers:kind==='pass'?0:players-1,computerDifficulty,names});
        if(current()){close();showSelectedMatch(match.id,match.invite_code);}
        return;
      }
      if(kind==='direct'||kind==='send'){
        const room=kind==='direct'?(await request('POST','/messenger/rooms',{members:[id]})).id:id;
        if(!current())return;
        await p.actions.queueChat(room,randomUUID(),action.text!);
      }
      if(kind==='save'||kind==='unsave')await p.actions.saveGame(id,kind==='save');
      setStatus(copyText(kind==='send'||kind==='direct'?'Message queued.':kind==='remind'?'Reminder set.':kind==='cancel'?'Reminder stopped.':'Favorites updated.'));
    }catch(e){fail(e);}finally{setWorking(false);}
  }
  useEffect(()=>{
    // After an initial GET failure state is still null. Clearing the error must
    // restart the request, even when there is no conversation to reset.
    if(!allowed||error||state&&!state.busy)return;
    let done=false;
    const timer=setTimeout(async()=>{
      try{
        const result:Conversation=await request('GET','/personal-agent');
        if(done||!current())return;
        if(state&&result.version!==state.version&&submitted.current===state.version){update({...state});return;}
        update(result);
        if(result.action&&submitted.current===result.version&&navigation.includes(result.action.kind)){
          submitted.current=null;
          await decide(result.action,true);
        }
      }catch(e){if(!done)fail(e);}
    },state?1800:0);
    return ()=>{done=true;clearTimeout(timer);};
  },[allowed,error,state]);
  async function send(){
    if(!draft.trim()||working||!state||state.busy)return;
    setWorking(true);setError('');setStatus('');
    try{
      if(!await permitted()){setAllowed(false);return;}
      if(!current())return;
      const result:Conversation=await request('POST','/personal-agent',{message:draft.trim(),context:context(p,screen,room,rankedDailyChallenge),consent:true});
      submitted.current=result.version;update(result);setDraft('');
    }catch(e){fail(e);}finally{setWorking(false);}
  }
  const days=useChatDays((state?.history??[]).map((item,index)=>({...item,key:String(index)})),p.locale,
    (item,showTime)=><View style={chatBubble(item.role==='user')}>
      <Copy selectable>{item.text}</Copy>
      {showTime&&<Copy muted style={{alignSelf:'flex-end',fontSize:11,lineHeight:18}}>
        {formatActivityTimestamp(item.stamp,p.locale,{style:'time'})}
      </Copy>}
    </View>,'agent-pinned-day');
  const [difficultyToken,setDifficultyToken]=useState<string>();
  const [passToken,setPassToken]=useState<string>();
  const suggestion=rankedDailyChallenge&&state?.action?.kind==='move'?null:state?.action;
  const greeting=discovery?'Want help finding a game? Tell me what you like, or who you’re playing with.':
    screen==='match'&&!rankedDailyChallenge?'Want a hint, a rules explanation, or help choosing your next move?':'What would you like to do? I can find a game, check on friends, or help with a match.';
  const headerAction=<Row style={{flexWrap:'nowrap'}}>
    <AgentMark/>
    <Button compact secondary label={copyText('Report an agent reply')} icon={<BugGlyph/>} onPress={openAgentReplyReport}>{null}</Button>
  </Row>;
  const passSetup=suggestion?.kind==='pass'&&suggestion.token===passToken&&suggestion.players;
  const cancelPass=()=>setPassToken(undefined);
  return <Dialog visible title={copyText(passSetup?'Pass and play':'Personal agent')}
    onClose={passSetup?(working?undefined:cancelPass):close} headerAction={passSetup?undefined:headerAction}
    fixedBody={allowed===true&&!passSetup} avoidKeyboard={Boolean(passSetup)}>
    {passSetup&&suggestion?<PassAndPlayNames key={suggestion.token} players={passSetup} pending={working}
      displayName={p.profile?.display_name||p.account?.display_name} onClose={cancelPass}
      onStart={names=>decide(suggestion,true,undefined,names)}/>:<>
    {allowed===null&&!error&&<Copy muted>{copyText('Loading…')}</Copy>}
    {allowed===false?<View style={{gap:16}}>
      <Copy>{copyText('Allow BuildPlay to share your requests, conversation, saved notes, game activity and relevant chats, friends and match views with OpenAI? The agent can search the web for public information.')}</Copy>
      <Copy small muted>{copyText('BuildPlay saves recent conversation and preferences in your account. You can ask me to forget preferences. Sharing applies across devices. Change it in Account.')}</Copy>
      <Row><Button secondary onPress={close}>{copyText('Cancel')}</Button>
        <Button onPress={async()=>{try{await client.change('agent',true);if(!current())return;setAllowed(true);setError('');}catch(e){fail(e);}}}>{copyText('Allow and continue')}</Button></Row>
    </View>:allowed&&<View style={{height:Math.min(520,height*.62),flexShrink:1,gap:12}}>
      {days.header}
      <ScrollView ref={scroll} testID="agent-history" keyboardShouldPersistTaps="handled" contentContainerStyle={{direction:'ltr',gap:8,paddingEnd:6}}
        scrollEventThrottle={16} onScroll={event=>days.onScroll(event.nativeEvent.contentOffset.y)}
        onContentSizeChange={()=>scroll.current?.scrollToEnd({animated:false})}>
        {days.content}
        {(!state?.history.length||discovery&&!submitted.current)&&<View style={chatBubble(false)}><Copy>{copyText(greeting)}</Copy></View>}
        {state?.busy&&<View style={chatBubble(false)}><Copy muted accessibilityLiveRegion="polite">{copyText('Thinking…')}</Copy></View>}
        {suggestion&&<View style={[chatBubble(false),{gap:8,borderWidth:1,borderColor:colors.purple,padding:12}]}>
          <Copy style={{fontWeight:'700'}}>{copyText(labels[suggestion.kind]||'Open')}</Copy>
          {suggestion.kind!=='web'&&<Copy>{suggestion.label||suggestion.id}</Copy>}
          {suggestion.players&&<Copy>{playerCountLabel(suggestion.players)}</Copy>}
          {suggestion.text&&<Copy selectable>{suggestion.text}</Copy>}
          {suggestion.kind==='remind'&&<Copy>{copyText('In {v0} minutes',{v0:suggestion.minutes})}
            {!!suggestion.interval&&copyText(' · Every {v0} minutes',{v0:suggestion.interval})}</Copy>}
          {suggestion.kind==='computer'&&difficultyToken===suggestion.token&&<>
            <Copy>{copyText('Computer difficulty')}</Copy>
            <ComputerDifficultyChoices disabled={working} onChoose={difficulty=>void decide(suggestion,true,difficulty)}/>
          </>}
          <Row>{(suggestion.kind!=='computer'||difficultyToken!==suggestion.token)&&
            <Button compact disabled={working} onPress={()=>{
              if(suggestion.kind==='computer')setDifficultyToken(suggestion.token);
              else if(suggestion.kind==='pass'&&(suggestion.players??0)>1)setPassToken(suggestion.token);
              else void decide(suggestion,true);
            }}>{copyText('Confirm')}</Button>}
            <Button compact secondary disabled={working} onPress={()=>decide(suggestion,false)}>{copyText('Dismiss')}</Button></Row>
        </View>}
        {!!status&&<Copy accessibilityLiveRegion="polite">{status}</Copy>}
      </ScrollView>
      <View style={{flexDirection:'row',gap:8,alignItems:'flex-end'}}>
        <View style={{flex:1}}><Field label={copyText('Message')} value={draft} maxLength={3000} editable={!working}
          placeholder={copyText('Ask me anything…')} onChangeText={setDraft} onSubmitEditing={send}/></View>
        <Button disabled={!state||working||state.busy||!draft.trim()} onPress={send}>{copyText('Send')}</Button>
      </View>
    </View>}
    </>}
    {!!error&&<View style={{marginTop:12,gap:8}}><Notice error>{error}</Notice>
      {allowed===null&&<Button secondary onPress={()=>setError('')}>{copyText('Try again')}</Button>}
      {allowed&&<Button secondary onPress={()=>{setError('');update(null);}}>{copyText('Refresh')}</Button>}</View>}
  </Dialog>;
}
