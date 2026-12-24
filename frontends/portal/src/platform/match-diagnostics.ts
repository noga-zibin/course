import {AppState, Platform} from 'react-native';
import {useLayoutEffect, useRef} from 'react';
import {createMatchDiagnostics, matchDiagnosticScope} from '../core/match-diagnostics';
import * as storage from './storage';

const recorder = createMatchDiagnostics(storage);
export const previousMatchRun = (base: string, account?: string) => recorder.previousRun(matchDiagnosticScope(base, account));

export function useMatchDiagnostics(ready: boolean, base: string, account: string | undefined, inMatch: boolean, chatOpen: boolean) {
  const enabled = Platform.OS === 'ios' && ready;
  const scope = enabled ? matchDiagnosticScope(base, account) : null;
  const view = useRef({scope, inMatch: false, chatOpen: false});
  useLayoutEffect(() => {
    if (enabled) void recorder.setScope(scope);
  }, [enabled, scope]);
  useLayoutEffect(() => {
    const last = view.current.scope === scope ? view.current : {inMatch: false, chatOpen: false};
    view.current = {scope, inMatch, chatOpen};
    if (!scope) return;
    if (inMatch && !last.inMatch) void recorder.record(scope, 'match_enter');
    if (chatOpen !== last.chatOpen) void recorder.record(scope, chatOpen ? 'chat_open' : 'chat_closed');
    if (!inMatch && last.inMatch) void recorder.record(scope, 'match_leave');
  }, [scope, inMatch, chatOpen]);
  useLayoutEffect(() => {
    if (!scope || !inMatch) return;
    const lifecycle = (state: typeof AppState.currentState) => {
      if (state === 'active') void recorder.record(scope, 'app_active');
      if (state === 'inactive') void recorder.record(scope, 'app_inactive');
      if (state === 'background') void recorder.record(scope, 'app_background');
    };
    const subscription = AppState.addEventListener('change', lifecycle);
    lifecycle(AppState.currentState);
    const timer = setInterval(() => {
      if (AppState.currentState === 'active') void recorder.record(scope, 'foreground_tick');
    }, 10_000);
    return () => { subscription.remove(); clearInterval(timer); };
  }, [scope, inMatch]);
  return (kind: 'chat_open_requested' | 'chat_close_requested') => {
    if (inMatch) void recorder.record(scope, kind);
  };
}
