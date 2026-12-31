import {useCallback,useEffect,useRef,useState} from 'react';
import type {usePortal} from '../core';

type Portal=ReturnType<typeof usePortal>;
type Suggestion=Awaited<ReturnType<Portal['actions']['suggestMove']>>;
type Hint={key:string;phase:'ask'|'loading'|'animating'|'confirm'|'saving';suggestion?:Suggestion};

export function useMoveHint(p:Portal,scope:string,available:boolean){
  const match=p.selectedMatch;
  const actor=available&&p.replayIndex===null&&p.game?.server_code
    ?p.actions.presentationMessage()?.acting_for_player_index:null;
  const key=actor!=null?JSON.stringify([scope,actor,match?.move_count,match?.local_revision]):null;
  const [stored,setHint]=useState<Hint|null>(null);
  const hint=stored?.key===key?stored:null;
  const [error,setError]=useState('');
  const request=useRef(0),moving=useRef(false),painted=useRef(false);
  const cancel=useCallback(()=>{request.current++;painted.current=false;setHint(null);},[]);
  useEffect(()=>{cancel();setError('');return ()=>{request.current++;};},[key,cancel]);

  const settle=useCallback(()=>{
    if(painted.current&&!moving.current)
      setHint(current=>current?.phase==='animating'?{...current,phase:'confirm'}:current);
  },[]);
  const onMotion=useCallback((busy:boolean)=>{moving.current=busy;settle();},[settle]);
  const onScene=useCallback((moveCount:number)=>{
    if(hint?.phase==='animating'&&hint.suggestion?.message?.move_count===moveCount){
      painted.current=true;settle();
    }
  },[hint,settle]);
  const proceed=async()=>{
    if(!hint)return;
    const token=++request.current;
    try{
      if(hint?.phase==='ask'){
        setHint({...hint,phase:'loading'});
        const suggestion=await p.actions.suggestMove();
        if(request.current===token)setHint({...hint,phase:suggestion.message?'animating':'confirm',suggestion});
      }else if(hint?.phase==='confirm'&&hint.suggestion){
        setHint({...hint,phase:'saving'});
        await hint.suggestion.accept();
        if(request.current===token)cancel();
      }
    }catch(reason){
      if(request.current===token){cancel();setError(reason instanceof Error?reason.message:String(reason));}
    }
  };
  return {state:hint,error,cancel,proceed,onMotion,onScene,
    open:key&&!hint?()=>{setError('');setHint({key,phase:'ask'});}:undefined};
}
