import type {Account, AccountData, Match} from './types';
import {DELETED_MATCH, needsCloudSave, REMOVED_SAVED_MATCH} from './single-player';

// Pre-split moves belong to the old seat. Preserve them on disk without
// replaying them or offering conflict recovery under a regular login.
export function legacyClubSave(data: AccountData, id: string, account: Account | null): boolean {
  return account?.account_type !== 'club' && !!(
    data.responses[`/matches/${encodeURIComponent(id)}`]?.club_match || data.conflicts[id]?.remote?.club_match
  );
}

// Summaries and downloaded boards can arrive independently. Joining a seat
// or timing out changes updated_at without advancing the move count.
export function newerMatch(candidate: Match, other: Match | undefined): boolean {
  if (!other) return false;
  if (candidate.move_count !== other.move_count) return candidate.move_count > other.move_count;
  return !!candidate.updated_at && !!other.updated_at && Date.parse(candidate.updated_at) > Date.parse(other.updated_at);
}

export function cachedMatchId(path: string): string | undefined {
  const id = /^\/(?:v2\/)?matches\/([^/?]+)(?:\/(?:moves|history))?(?:\?|$)/.exec(path)?.[1];
  if (!id) return;
  try {return decodeURIComponent(id);} catch {return id;}
}

function matchList(path: string): boolean {
  return /^\/(?:v2\/)?matches(?:\?|$)/.test(path);
}

export function cachedMatchIds(data: AccountData): Set<string> {
  const ids = new Set(Object.keys(data.local));
  if (data.selectedId) ids.add(data.selectedId);
  for (const [path,value] of Object.entries(data.responses)) {
    const id = cachedMatchId(path);
    if (id) ids.add(id);
    if (matchList(path)) {
      const rows = Array.isArray(value) ? value : value?.items;
      if (Array.isArray(rows)) for (const row of rows) if (typeof row?.id === 'string') ids.add(row.id);
    }
  }
  for (const id of [...ids]) {
    const local = data.local[id];
    if (data.creations?.[id] || data.queues[id]?.length || data.conflicts[id] || local && needsCloudSave(local)) ids.delete(id);
  }
  return ids;
}

export function removeCachedMatches(data: AccountData, ids: Set<string>) {
  for (const id of ids) {
    delete data.local[id];
    if (data.selectedId === id) data.selectedId = null;
  }
  for (const [path,value] of Object.entries(data.responses)) {
    const id = cachedMatchId(path);
    if (id && ids.has(id)) {
      delete data.responses[path];
      if (data.responseRecency) delete data.responseRecency[path];
    } else if (matchList(path)) {
      const keep = (row: Match) => !ids.has(row?.id);
      if (Array.isArray(value)) data.responses[path] = value.filter(keep);
      else if (Array.isArray(value?.items)) data.responses[path] = {...value,items:value.items.filter(keep)};
    }
  }
}

/** Keep only the hide marker so a late response cannot restore a retired copy. */
export function retireSavedMatch(data: AccountData, id: string) {
  data.archives.push({kind:REMOVED_SAVED_MATCH,id});
  delete data.queues[id];
  delete data.conflicts[id];
  if(data.creations)delete data.creations[id];
  removeCachedMatches(data,new Set([id]));
}

export function reconcileMatchCache(data: AccountData, candidates: Set<string>, server: Set<string>) {
  const removed = new Set<string>();
  for (const id of candidates) {
    const local = data.local[id];
    if (server.has(id) || data.creations?.[id] || data.queues[id]?.length || data.conflicts[id]
        || local && (needsCloudSave(local) || local.cloud_inflight)) continue;
    removed.add(id);
  }
  removeCachedMatches(data,removed);
  // Older clients stored entire boards in hide records. Only the ID is
  // needed to keep a still-listed cloud match hidden on this device.
  data.archivedMatches = data.archivedMatches.filter(row => server.has(row?.id)).map(({id}) => ({id}));
  data.archives = data.archives.flatMap(row => {
    if (row?.kind === REMOVED_SAVED_MATCH || row?.kind === DELETED_MATCH) return [{kind:row.kind,id:row.id}];
    if (row?.kind === 'device-turn-conflict' && data.conflicts[row.id]) return [row];
    return [];
  });
  return removed;
}
