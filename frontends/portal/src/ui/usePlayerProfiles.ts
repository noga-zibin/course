import {useEffect, useState} from 'react';
import {AppState, Platform} from 'react-native';
import type {PublicAppearance} from '../core/types';
import {useApp} from './context';

type Profile = PublicAppearance & {id:string; display_name:string};

// Room membership contains names saved when the room was created. Resolve the
// current look in batches, independently of message history and its poll cursor.
export function usePlayerProfiles(ids: (string | undefined)[], live = false) {
  const {p} = useApp();
  const me = p.account?.canonical_user_id || p.account?.id;
  const key = [...new Set(ids.filter(id => id && id !== me))].sort().join(',');
  const [profiles, setProfiles] = useState<Record<string, Profile>>({});
  useEffect(() => {
    if (!key || !p.network) return;
    const players = key.split(',');
    let active = true, busy = false;
    async function refresh() {
      if (busy || AppState.currentState === 'background' || (Platform.OS === 'web' && document.hidden)) return;
      busy = true;
      try {
        const next: Record<string, Profile> = {};
        for (let i = 0; active && i < players.length; i += 100) {
          const batch = encodeURIComponent(players.slice(i, i + 100).join(','));
          const rows: Profile[] = await p.actions.messengerRequest('GET', '/users?ids=' + batch);
          for (const row of rows) next[row.id] = row;
        }
        if (active) setProfiles(next);
      } catch { /* Keep cached profiles or room initials while offline. */ }
      finally {busy = false;}
    }
    void refresh();
    const resume = AppState.addEventListener('change', state => {if (state === 'active') void refresh();});
    const timer = live ? setInterval(refresh, 60000) : undefined;
    return () => {active = false; resume.remove(); clearInterval(timer);};
  }, [key, live, p.network, p.actions, p.baseUrl, me]);
  return (id?: string): Profile | undefined => id
    ? (id === me ? p.profile : profiles[id]) ?? p.profiles[id] : undefined;
}
