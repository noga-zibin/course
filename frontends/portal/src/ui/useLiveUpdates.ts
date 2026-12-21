import {useEffect} from 'react';
import {AppState, Platform} from 'react-native';
import {live} from '../core/live';
import type {Portal} from './context';

export const foreground = () => AppState.currentState === 'active' && (Platform.OS !== 'web' || !document.hidden);

export function useLiveUpdates(p:Portal, localOnly:boolean) {
  const match_id = p.selectedMatch?.localMode ? undefined : p.selectedMatch?.id;
  useEffect(() => {
    if (!p.ready || !p.liveUpdates || !p.network || localOnly || (!p.account && !match_id) ||
        typeof WebSocket === 'undefined') return;
    let disconnect:(()=>void)|undefined;
    const update = () => {
      if (foreground()) {
        disconnect ??= live.connect(p.baseUrl, () =>
          p.actions.request('POST', '/v2/live-ticket', {match_id}, 'inline'));
      } else {
        disconnect?.();
        disconnect = undefined;
      }
    };
    const subscription = AppState.addEventListener('change', update);
    if (Platform.OS === 'web') document.addEventListener('visibilitychange', update);
    update();
    return () => {
      subscription.remove();
      if (Platform.OS === 'web') document.removeEventListener('visibilitychange', update);
      disconnect?.();
    };
  }, [p.ready,p.liveUpdates,p.network,p.baseUrl,p.account?.id,p.account?.password,p.accountGeneration,
      p.actions,localOnly,match_id]);
}
