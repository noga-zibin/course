import React,{useEffect,useId,useRef,useState} from 'react';
import {Platform,Pressable,ScrollView,View} from 'react-native';
import type {Game} from '../core/types';
import {ApiError} from '../core/api';
import {gameSearchWords,gameSuggestionForSubmit,gameSuggestionMatches} from '../core/game-search';
import {copyText} from '../platform/i18n';
import {Button,Copy,Field,colors} from './components';
import {text,useApp} from './context';

export function GameSearch({catalogStatus}: {catalogStatus?:string}){
  const {p,run,openGame}=useApp();
  const [query,setQuery]=useState(''),[expanded,setExpanded]=useState(false),[activeId,setActiveId]=useState<string|null>(null);
  const pendingSubmit=useRef<string|null>(null);
  const [attempt,setAttempt]=useState(0);
  const [response,setResponse]=useState<{query:string;scope:string;games:Game[];loading:boolean;error:string|null}>({query:'',scope:'',games:[],loading:false,error:null});
  const root=useRef<React.ComponentRef<typeof View>>(null),pressing=useRef(false),blurTimer=useRef<ReturnType<typeof setTimeout>|null>(null);
  const listId=`game-suggestions-${useId()}`,scope=JSON.stringify([p.baseUrl,p.account?.id,p.locale]);
  const current=response.query===query&&response.scope===scope;
  const suggestions=gameSuggestionMatches([...p.recentGames,...p.popularGames,...Object.values(p.categoryGames).flat(),...p.games,...p.savedGames],query,6,current?response.games:[]);
  const active=suggestions.findIndex(({game})=>game.id===activeId);
  const visible=expanded&&gameSearchWords(query).length>0;
  useEffect(()=>{
    let alive=true;
    if(!visible)return;
    setResponse({query,scope,games:[],loading:true,error:null});
    const timer=setTimeout(()=>{
      void p.actions.suggestGames(query).then(games=>{if(alive)setResponse({query,scope,games,loading:false,error:null});},error=>{
        if(alive)setResponse({query,scope,games:[],loading:false,error:error instanceof ApiError&&error.status>=400&&error.status<500?error.message:copyText('Search is unavailable. Try again.')});
      });
    },200);
    return()=>{alive=false;clearTimeout(timer);};
  },[query,scope,visible,attempt]);
  useEffect(()=>()=>{if(blurTimer.current)clearTimeout(blurTimer.current);},[]);
  const closeWhenOutside=()=>{
    if(blurTimer.current)clearTimeout(blurTimer.current);
    blurTimer.current=setTimeout(()=>{
      if(pressing.current)return;
      if(Platform.OS==='web'&&typeof document!=='undefined'&&(root.current as unknown as HTMLElement)?.contains(document.activeElement))return;
      close();
    },Platform.OS==='web'?0:150);
  };
  const close=()=>{pendingSubmit.current=null;setExpanded(false);setActiveId(null);};
  const choose=({game}:{game:Game})=>{close();void run(()=>openGame(game.id,game.game_code));};
  const submit=()=>{
    if(!visible)return;
    const selected=gameSuggestionForSubmit(suggestions,activeId);
    if(selected)choose(selected);
    else if(activeId===null&&(!current||response.loading))pendingSubmit.current=scope;
  };
  // A phone keyboard can submit during the debounce, before remote-only
  // matches arrive. Typing, blur, Escape and account changes cancel it.
  useEffect(()=>{
    if(!visible||pendingSubmit.current!==scope||!current||response.loading)return;
    pendingSubmit.current=null;
    if(!response.error&&suggestions.length)choose(suggestions[0]);
  },[visible,scope,current,response]);
  const retry=()=>{
    if(blurTimer.current)clearTimeout(blurTimer.current);
    setExpanded(true);
    setAttempt(value=>value+1);
  };
  return <View ref={root} testID="game-search" style={{gap:8}}>
    <Field label={text(p,'ui.games.search','Search games')} labelStatus={catalogStatus} placeholder={text(p,'ui.games.search_placeholder','Find a game…')} value={query}
      accessibilityRole="combobox" accessibilityState={{expanded:visible}} autoCapitalize="none" autoCorrect={false} maxLength={120} returnKeyType="search" blurOnSubmit={false}
      {...(Platform.OS==='web'?{'aria-autocomplete':'list' as const,'aria-expanded':visible,'aria-controls':visible?listId:undefined,'aria-activedescendant':visible&&active>=0&&suggestions[active]?`${listId}-${suggestions[active].game.id}`:undefined}:{})}
      onFocus={()=>setExpanded(true)} onBlur={closeWhenOutside}
      onChangeText={value=>{pendingSubmit.current=null;setQuery(value);setExpanded(true);setActiveId(null);}}
      onKeyPress={event=>{
        const key=event.nativeEvent.key;
        if(key==='Escape'){event.preventDefault();close();}
        else if(key==='ArrowDown'||key==='ArrowUp'){
          event.preventDefault();setExpanded(true);
          const next=key==='ArrowDown'?Math.min(active+1,suggestions.length-1):active<=0?suggestions.length-1:active-1;
          setActiveId(suggestions[next]?.game.id??null);
        }else if(key==='Enter'&&visible){event.preventDefault();submit();}
      }}
      onSubmitEditing={submit}/>
    {visible&&<View style={{backgroundColor:colors.surface,borderWidth:1,borderColor:colors.border,borderRadius:8,overflow:'hidden'}}>
      <ScrollView nativeID={listId} accessibilityRole={Platform.OS==='web'?'listbox':'list'} accessibilityLabel={copyText('Game suggestions')} keyboardShouldPersistTaps="handled" style={{maxHeight:330}}>
        {suggestions.map((match,index)=>{
          const {game,alternativeName}=match;
          const label=alternativeName?`${game.name} (${alternativeName})`:game.name;
          return <Pressable key={game.id} nativeID={`${listId}-${game.id}`} accessibilityRole={Platform.OS==='web'?'option':'button'} accessibilityLabel={label} accessibilityState={{selected:active===index}}
          {...(Platform.OS==='web'?{tabIndex:-1,'aria-selected':active===index}:{})} onPressIn={()=>{pressing.current=true;}} onPressOut={()=>{pressing.current=false;}} onBlur={closeWhenOutside}
          onPress={()=>choose(match)} style={({pressed})=>({paddingHorizontal:14,paddingVertical:13,minHeight:48,backgroundColor:active===index||pressed?colors.raised:colors.surface,borderBottomWidth:index<suggestions.length-1?1:0,borderBottomColor:colors.border})}>
            <Copy>{label}</Copy>
          </Pressable>;
        })}
      </ScrollView>
      <View accessibilityLiveRegion="polite" style={{paddingHorizontal:14,paddingVertical:8,gap:8}}>
        {current&&response.error?<><Copy small muted>{response.error}</Copy><Button compact secondary onPress={retry}>{copyText('Try again')}</Button></>
          :current&&response.loading?(!catalogStatus&&<Copy small muted>{text(p,'ui.action.loading','Loading games…')}</Copy>)
          :!suggestions.length?<Copy small muted>{text(p,'ui.games.empty','No games found. Try another search.')}</Copy>:null}
      </View>
    </View>}
  </View>;
}
