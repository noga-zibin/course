import {useMoveHint} from './useMoveHint';
import {AccountScopeChangedError} from '../core/account-scope';
import {OfflineReadError} from '../core/api';
import {useCallback,useEffect,useRef,useState} from 'react';
import type {usePortal} from '../core';
import {copyText} from '../platform/i18n';
import {reportClientIssue} from '../core/reporting';

type HistoryAction = 'start'|'previous'|'play'|'next'|'end';

export type MatchHistoryControls={
  onHint?:()=>void;
  puzzle?:boolean;
  pendingAction:HistoryAction|null;
  atStart:boolean;atEnd:boolean;playing:boolean;disabled:boolean;endDisabled:boolean;
  onStart:()=>void;onPrevious:()=>void;onPlayPause:()=>void;onNext:()=>void;onEnd:()=>void;
  position:number;total:number;
};

type HistorySnapshot={
  scope:string;total:number;replayIndex:number|null;ready:boolean;
  replay:(index:number|null)=>Promise<number|void>;
};
type HistoryOptions={
  snapshot:()=>HistorySnapshot;onChange:()=>void;onError?:(error:Error)=>void;
  wait?:(milliseconds:number)=>Promise<void>;now?:()=>number;
  // Settled-board dwell between autoplay moves. Match replay keeps the
  // original 420ms; walkthroughs pass a longer hold and a speed getter so
  // the reader can slow the silent run without changing move animations,
  // whose duration belongs to each game.
  holdMs?:number;speed?:()=>number;
};

/** Owns the asynchronous playback lifetime independently of the menu or board. */
export function createMatchHistoryController(options:HistoryOptions){
  let scope=options.snapshot().scope,epoch=0,request=0,playing=false;
  let pendingAction:HistoryAction|null=null;
  let painted:number|null=null,motion=false,disposed=false,error:string|null=null,minimum=0;
  const wait=options.wait??(milliseconds=>new Promise<void>(resolve=>setTimeout(resolve,milliseconds)));
  const now=options.now??Date.now;
  const changed=()=>{if(!disposed)options.onChange();};
  const valid=(expectedScope:string,token:number)=>!disposed&&scope===expectedScope&&options.snapshot().scope===expectedScope&&epoch===token;
  const synchronize=()=>{
    const next=options.snapshot().scope;
    if(scope===next)return;
    scope=next;epoch++;request++;pendingAction=null;playing=false;painted=null;motion=false;error=null;minimum=0;
  };
  const state=()=>{
    synchronize();
    const current=options.snapshot(),total=Math.max(0,current.total),position=Math.max(0,Math.min(total,current.replayIndex??total));
    return {atStart:position<=minimum,atEnd:position===total,playing,disabled:!current.ready||Boolean(pendingAction)||total<=minimum,position,total};
  };
  const canSeekEnd=()=>{
    const current=state();
    return playing?options.snapshot().ready:!current.disabled&&!current.atEnd;
  };
  const stopPlayback=()=>{epoch++;if(playing){playing=false;changed();}};
  const recordError=(reason:unknown,expectedScope:string)=>{
    if(reason instanceof AccountScopeChangedError||disposed||scope!==expectedScope||options.snapshot().scope!==expectedScope)return;
    const failure=reason instanceof Error?reason:new Error(String(reason));
    error=failure.message;
    if(!(failure instanceof OfflineReadError))options.onError?.(failure);
    changed();
  };
  async function show(index:number|null,expectedScope:string,token:number,action:HistoryAction){
    if(!valid(expectedScope,token)||pendingAction||!options.snapshot().ready)return null;
    const id=++request;pendingAction=action;error=null;changed();
    try{
      const result=await options.snapshot().replay(index);
      // A numeric request returning undefined was superseded inside the store.
      if(!valid(expectedScope,token)||index!==null&&result===undefined)return null;
      if(index===0&&typeof result==='number'&&result>0)minimum=result;
      return {index:index===null?null:result as number};
    }finally{if(request===id){pendingAction=null;changed();}}
  }
  async function seek(target:Exclude<HistoryAction,'play'>){
    const current=state();
    if(target==='end'){
      if(!canSeekEnd())return;
      // An explicit jump supersedes any automatic frame already loading.
      if(playing&&pendingAction){request++;pendingAction=null;}
    }else if(current.disabled)return;
    if((target==='start'||target==='previous')&&current.atStart)return;
    if(target==='next'&&current.atEnd)return;
    stopPlayback();const expectedScope=scope,token=epoch;
    const index=target==='start'?minimum:target==='previous'?Math.max(minimum,current.position-1):target==='end'||current.position+1>=current.total?null:current.position+1;
    try{
      const shown=await show(index,expectedScope,token,target);
      // Some older histories have no playable initial frame and promote zero
      // to move one. That frame may already be the latest position.
      if(shown&&shown.index!==null&&shown.index>=options.snapshot().total)await show(null,expectedScope,token,target);
    }catch(reason){if(valid(expectedScope,token))recordError(reason,expectedScope);}
  }
  async function playPause(){
    synchronize();if(playing){stopPlayback();return;}
    const current=state();if(current.disabled)return;
    const expectedScope=scope,token=++epoch,end=current.total;
    const active=()=>valid(expectedScope,token)&&options.snapshot().ready;
    let index=current.atEnd?minimum:Math.max(minimum,current.position);
    playing=true;error=null;changed();
    try{
      const first=await show(index,expectedScope,token,'play');if(!first)return;
      index=first.index!;
      while(active()){
        const until=now()+15000;
        while(active()&&(painted!==index||motion)){
          if(now()>until)throw new Error(copyText('The history frame could not finish rendering. Try stepping through it manually.'));
          await wait(40);
        }
        if(!active())return;
        // Leave the settled board visible before starting the next move.
        const speed=options.speed?.()??1;
        await wait((options.holdMs??420)/(speed>0?speed:1));if(!active())return;
        if(index>=end||index>=options.snapshot().total){await show(null,expectedScope,token,'play');return;}
        const next=await show(index+1,expectedScope,token,'play');if(!next)return;
        if(next.index===null||next.index<=index)return;
        index=next.index;
      }
    }catch(reason){if(valid(expectedScope,token))recordError(reason,expectedScope);}
    finally{if(valid(expectedScope,token)){playing=false;changed();}}
  }
  return {
    state,canSeekEnd,pendingAction:()=>pendingAction,error:()=>error,stopPlayback,seek,playPause,
    onAnimationStateChange:(expectedScope:string,busy:boolean)=>{if(!disposed&&scope===expectedScope&&options.snapshot().scope===expectedScope)motion=busy;},
    onScene:(expectedScope:string,_scene:unknown,applied:any)=>{if(!disposed&&scope===expectedScope&&options.snapshot().scope===expectedScope)painted=applied.replay?.index??null;},
    mount:()=>{disposed=false;synchronize();},
    dispose:()=>{disposed=true;epoch++;request++;pendingAction=null;playing=false;},
  };
}

export function historyControls(history:ReturnType<typeof createMatchHistoryController>):MatchHistoryControls {
  const current=history.state();
  return {...current,pendingAction:history.pendingAction(),endDisabled:!history.canSeekEnd(),
    onStart:()=>{void history.seek('start');},onPrevious:()=>{void history.seek('previous');},
    onPlayPause:()=>{void history.playPause();},onNext:()=>{void history.seek('next');},onEnd:()=>{void history.seek('end');}};
}

export function useMatchHistory(p:ReturnType<typeof usePortal>){
  const [,render]=useState(0),match=p.selectedMatch;
  const scope=JSON.stringify([p.baseUrl,p.account?.id,match?.id,p.locale]);
  const [pendingInputScope,setPendingInputScope]=useState<string>();
  const onInputPendingChange=useCallback((pending:boolean)=>{
    setPendingInputScope(previous=>pending?scope:previous===scope?undefined:previous);
  },[scope]);
  const snapshot=useRef<HistorySnapshot>(null!);
  snapshot.current={scope,total:match?.move_count??0,replayIndex:p.replayIndex,
    ready:Boolean(p.ready&&match&&match.status!=='waiting_for_players'&&!match.awaitingHandoff&&p.game?.declarative_ui),
    replay:p.actions.replay};
  const controller=useRef<ReturnType<typeof createMatchHistoryController>>(null!);
  if(!controller.current)controller.current=createMatchHistoryController({snapshot:()=>snapshot.current,onChange:()=>render(value=>value+1),onError:reason=>reportClientIssue('game_error',reason)});
  const history=controller.current;
  useEffect(()=>{history.mount();return()=>history.dispose();},[history]);
  const controls=historyControls(history);
  const hint=useMoveHint(p,scope,snapshot.current.ready&&controls.atEnd&&!controls.playing&&!controls.pendingAction);
  const onAnimationStateChange=useCallback((busy:boolean)=>{
    history.onAnimationStateChange(scope,busy);hint.onMotion(busy);
  },[history,scope,hint.onMotion]);
  const onScene=useCallback((scene:unknown,applied:any)=>{
    history.onScene(scope,scene,applied);hint.onScene(applied.move_count);
  },[history,scope,hint.onScene]);
  controls.onHint=hint.open;
  if(hint.state)controls.disabled=true;
  return {controls,hint,onAnimationStateChange,onInputPendingChange,inputPending:pendingInputScope===scope,onScene,stopPlayback:history.stopPlayback,error:hint.error||history.error()};
}
export type MatchHistoryController=ReturnType<typeof useMatchHistory>;
