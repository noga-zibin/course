import {useEffect, useState} from 'react';
import type {InAppNotification, Match} from '../core/types';
import {copyText} from '../platform/i18n';
import {useApp} from './context';
import {usePlayerProfiles} from './usePlayerProfiles';

export function useNotificationTitles(items: InAppNotification[]) {
  const {p} = useApp();
  const me = p.profile?.id || p.account?.canonical_user_id || p.account?.id;
  const ids = new Set(items.flatMap(item => item.event === 'match_over' && item.match_id ? [item.match_id] : []));
  const matches = new Map<string, Match>();
  if (ids.size) {
    for (const match of p.myMatches) {
      if (ids.has(match.id) && match.status === 'over') matches.set(match.id, match);
    }
  }

  // A finished result can outlive the first page of Matches. Read only missing
  // summaries in the same batches as match sync, without opening a board.
  const missing = [...ids].filter(id => !matches.has(id)).sort().join(',');
  const [older, setOlder] = useState<Match[]>([]);
  useEffect(() => {
    if (!p.network || !p.messengerAvailable || !missing) return;
    const pending = missing.split(',');
    let active = true;
    async function load() {
      const results: Match[] = [];
      while (active && pending.length) {
        const versions = Object.fromEntries(pending.splice(0, 50).map(id => [id, null]));
        const page = await p.actions.messengerRequest('POST', '/messenger/match-changes', {versions});
        results.push(...page.items);
      }
      if (active) setOlder(results);
    }
    void load().catch(() => {}); // A failed lookup must leave the original result actionable.
    return () => { active = false; };
  }, [missing, p.network, p.messengerAvailable, p.actions, p.baseUrl, me]);
  for (const match of older) {
    if (ids.has(match.id) && !matches.has(match.id)) matches.set(match.id, match);
  }

  const opponents = new Map<string, string[]>();
  for (const match of matches.values()) {
    if (!me || !match.players.some(player => player.user_id === me)) continue;
    const players = match.players.flatMap(player =>
      !player.vacant && player.user_id && player.user_id !== me ? [player.user_id] : []);
    opponents.set(match.id, players);
  }
  const profileFor = usePlayerProfiles([...opponents.values()].flat().filter(id => !p.profiles[id]?.display_name));
  return (item: InAppNotification) => {
    if (item.event !== 'match_over' || !item.match_id) return item.title;
    const names = opponents.get(item.match_id)?.map(id => profileFor(id)?.display_name).filter(Boolean);
    return names?.length ? copyText('{v0} against {v1}', {v0: item.title, v1: names.join(', ')}) : item.title;
  };
}
