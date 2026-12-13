import {useEffect,useRef} from 'react';
import {AppState,Platform} from 'react-native';
import type {InAppNotification} from '../core/types';
import type {Portal} from './context';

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
