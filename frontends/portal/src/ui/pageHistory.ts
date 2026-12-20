import {useCallback,useRef,useState} from 'react';
import {Platform} from 'react-native';

const web=Platform.OS==='web';
const browserDepth=()=>Number(window.history.state?.buildPlayPageDepth)||0;
const gamesPath='/portal#games';

export const portalPath=(fragment:string)=>'/portal#'+fragment;
export const matchPath=(id:string)=>portalPath('match='+encodeURIComponent(id));

export function usePageHistory(){
  const stack=useRef([gamesPath]);
  const browserUrl=useRef(web?window.location.href:'');
  const browserBackPending=useRef(false);
  const [depth,setDepth]=useState(()=>web?browserDepth():0);

  const write=useCallback((path:string,replace=false,matchId?:string)=>{
    if(!web){
      const routes=stack.current;
      if(routes[routes.length-1]===path)return;
      if(replace)routes[routes.length-1]=path;
      else routes.push(path);
      setDepth(routes.length-1);
      return;
    }
    const current=new URL(window.location.href);
    const next=new URL(path,current);
    if(next.href===current.href&&(!replace||window.history.state?.buildPlayMatchId===matchId))return;
    if(!replace&&path===gamesPath&&!current.hash&&!current.search&&
      ['/','/portal','/portal/','/static/portal.html','/static/app/','/static/app/index.html'].includes(current.pathname))return;
    const matchState={buildPlayMatchId:matchId};
    if(replace) window.history.replaceState({...window.history.state,...matchState},'',next);
    else {
      const depth=browserDepth()+1;
      if(window.history.state?.buildPlayPageDepth===undefined){
        window.history.replaceState({...window.history.state,buildPlayPageDepth:0},'');
      }
      window.history.pushState({buildPlayPageDepth:depth,...matchState},'',next);
      setDepth(depth);
    }
    browserUrl.current=next.href;
  },[]);

  const readBrowserLocation=()=>{
    browserBackPending.current=false;
    setDepth(browserDepth());
    const href=window.location.href;
    if(browserUrl.current===href)return;
    browserUrl.current=href;
    const state=window.history.state;
    return {
      url:state?.buildPlayMatchId?matchPath(state.buildPlayMatchId):href,
      managed:state?.buildPlayPageDepth!==undefined,
    };
  };

  const back=(restore:(path:string)=>void)=>{
    if(web){
      if(!browserDepth()||browserBackPending.current)return false;
      browserBackPending.current=true;
      window.history.back();
    }else{
      const routes=stack.current;
      if(routes.length<2)return false;
      routes.pop();
      setDepth(routes.length-1);
      restore(routes[routes.length-1]);
    }
    return true;
  };
  return {canGoBack:depth>0,write,readBrowserLocation,back};
}
