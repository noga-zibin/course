import {useCallback,useEffect,useRef,useState} from 'react';
import {AppState,Dimensions,Platform,type View} from 'react-native';
import type {InAppNotification} from '../core/types';
import type {Portal} from './context';
import {useDialogCount} from './bugModal';

/** Clear only snapshots seen at the current destination. Inbox polling retries failures. */
export function useReadNotifications(p:Portal, matches:((item:InAppNotification)=>boolean)|null) {
  const scope=JSON.stringify([p.baseUrl,p.account?.id]);
  const active=useRef({scope,pending:new Set<string>()});
  useEffect(()=>{
    if(active.current.scope!==scope)active.current={scope,pending:new Set()};
    if(!matches||!p.ready||!p.account||!p.network||AppState.currentState!=='active'||
      (Platform.OS==='web'&&document.hidden))return;
    const {pending}=active.current;
    for(const item of p.notifications){
      if(item.read_at||pending.has(item.id)||!matches(item))continue;
      pending.add(item.id);
      void p.actions.dismissNotification(item.id).catch(()=>{}).finally(()=>pending.delete(item.id));
    }
    if(p.notificationCursor)void p.actions.refreshNotifications(true).catch(()=>{});
  },[matches,p.actions,p.notifications,p.notificationCursor,p.ready,p.network,scope]);
}

export type TurnLabels=Map<string,React.ComponentRef<typeof View>>;

/** Only the visible "Your turn" labels count as seen in a scrollable carousel. */
export function useReadVisibleTurns(p:Portal, readable:boolean) {
  const labels=useRef<TurnLabels>(new Map()).current;
  const dialogs=useDialogCount();
  const [seen,setSeen]=useState<string[]>([]);
  const matches=useCallback((item:InAppNotification)=>seen.includes(item.id),[seen]);
  const active=readable&&!dialogs&&p.ready&&p.network&&!!p.account;
  useReadNotifications(p,active?matches:null);

  useEffect(()=>{
    if(!active)return;
    const pending=p.notifications.filter(item=>item.match_id&&labels.has(item.match_id)&&
      item.event!=='match_over'&&item.event!=='rematch_request'&&!seen.includes(item.id));
    if(!pending.length)return;
    let live=true;
    const check=()=>{
      if(AppState.currentState!=='active'||(Platform.OS==='web'&&document.hidden))return;
      const window=Dimensions.get('window');
      for(const item of pending){
        const label=item.match_id&&labels.get(item.match_id);
        if(!label)continue;
        label.measureInWindow((x,y,w,h)=>{
          const cx=x+w/2,cy=y+h/2;
          if(!live||w<=0||h<=0||cx<0||cx>=window.width||cy<0||cy>=window.height)return;
          if(Platform.OS==='web'&&!(label as unknown as HTMLElement).contains(document.elementFromPoint(cx,cy)))return;
          setSeen(previous=>[...previous.filter(id=>p.notifications.some(entry=>entry.id===id)),item.id]);
        });
      }
    };
    check();
    const timer=setInterval(check,600);
    return()=>{live=false;clearInterval(timer);};
  },[active,labels,p.myMatches,p.notifications,seen]);
  return labels;
}
