import {randomUUID} from 'expo-crypto';
import {useCallback,useRef,useState} from 'react';
import {Platform} from 'react-native';

const web=Platform.OS==='web';
const gamesPath='/portal#games';
const browserEndKey='buildplay.page-history-end';

type Position={index:number;end:number;trail?:string};
export type PageNavigation={onBack:()=>boolean;canGoBack:boolean;onForward?:()=>boolean};

export const portalPath=(fragment:string)=>'/portal#'+fragment;
export const matchPath=(id:string)=>portalPath('match='+encodeURIComponent(id));

function browserPosition(previous?:Position):Position {
  const state=window.history.state;
  if(state?.buildPlayPageDepth===undefined)return {index:0,end:0};
  const index=Number(state.buildPlayPageDepth)||0;
  const trail=state.buildPlayPageTrail??previous?.trail;
  let end=index;
  if(previous&&previous.trail===trail)end=Math.max(index,previous.end);
  if(trail)try{
    const saved=JSON.parse(window.sessionStorage.getItem(browserEndKey)||'null');
    if(saved?.trail===trail)end=Math.max(index,Number(saved.end)||0);
  }catch{/* Browsing without session storage still supports traversal. */}
  return {index,end,trail};
}

export function usePageHistory(){
  const routes=useRef([gamesPath]);
  const browserUrl=useRef(web?window.location.href:'');
  const browserStepPending=useRef(false);
  const [position,setPosition]=useState<Position>(()=>web?browserPosition():{index:0,end:0});
  const cursor=useRef(position);
  const update=useCallback((next:Position)=>{
    cursor.current=next;
    setPosition(next);
  },[]);

  const write=useCallback((path:string,replace=false,matchId?:string)=>{
    if(!web){
      const {index}=cursor.current;
      const entries=routes.current;
      if(entries[index]===path)return;
      if(replace)entries[index]=path;
      else{
        entries.length=index+1;
        entries.push(path);
        update({index:index+1,end:index+1});
      }
      return;
    }
    const current=new URL(window.location.href);
    const next=new URL(path,current);
    const state=window.history.state;
    if(next.href===current.href&&(!replace||state?.buildPlayMatchId===matchId))return;
    if(!replace&&path===gamesPath&&!current.hash&&!current.search&&
      ['/','/portal','/portal/','/static/portal.html','/static/app/','/static/app/index.html'].includes(current.pathname))return;
    const matchState={buildPlayMatchId:matchId};
    if(replace) window.history.replaceState({...state,...matchState},'',next);
    else {
      const {index,trail:currentTrail}=browserPosition(cursor.current);
      const trail=currentTrail??randomUUID();
      if(state?.buildPlayPageTrail!==trail){
        window.history.replaceState({...state,buildPlayPageDepth:index,buildPlayPageTrail:trail},'');
      }
      const depth=index+1;
      window.history.pushState({buildPlayPageDepth:depth,buildPlayPageTrail:trail,...matchState},'',next);
      try{window.sessionStorage.setItem(browserEndKey,JSON.stringify({trail,end:depth}));}
      catch{/* The in-memory cursor remains valid. */}
      update({index:depth,end:depth,trail});
    }
    browserUrl.current=next.href;
  },[update]);

  const readBrowserLocation=()=>{
    browserStepPending.current=false;
    const previous=cursor.current;
    const next=browserPosition(previous);
    const href=window.location.href;
    if(browserUrl.current===href&&previous.index===next.index&&previous.trail===next.trail)return;
    update(next);
    browserUrl.current=href;
    const state=window.history.state;
    return {
      url:state?.buildPlayMatchId?matchPath(state.buildPlayMatchId):href,
      managed:state?.buildPlayPageDepth!==undefined,
    };
  };

  const step=(offset:-1|1,restore:(path:string)=>void)=>{
    const current=web?browserPosition(cursor.current):cursor.current;
    const index=current.index+offset;
    if(index<0||index>current.end)return false;
    if(web){
      if(browserStepPending.current)return false;
      browserStepPending.current=true;
      window.history.go(offset);
    }else{
      update({...current,index});
      restore(routes.current[index]);
    }
    return true;
  };
  return {canGoBack:position.index>0,canGoForward:position.index<position.end,write,readBrowserLocation,step};
}
