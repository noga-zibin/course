import type {InAppNotification, Match} from './types';

/** One history per signed-in session. Closing a banner leaves its inbox item
 * unread, so remember every ID in a batch, including the ones we didn't show. */
export class NotificationHistory {
  private seen = new Set<string>();
  private initialized = false;

  observe(items: InAppNotification[], ready = false) {
    const initial = !this.initialized;
    const fresh = items.filter(item => !item.read_at && !this.seen.has(item.id));
    for (const item of items) this.seen.add(item.id);
    if (ready) this.initialized = true;
    return {initial, fresh};
  }
}

/** Match updates share one inbox row, including invitations and rematches. */
export function notificationMatchKey(item: InAppNotification, baseUrl: string): string {
  if (item.match_id) return `match:${item.match_id}`;
  const target = notificationTarget(item.url, baseUrl);
  if (target?.kind === 'feedback' && item.event === 'feedback') return `feedback:${target.id}`;
  if (target?.kind === 'chat' && item.event !== 'audio' && item.event !== 'video') return `chat:${target.id}`;
  if (target?.kind === 'match' || target?.kind === 'rematch') return `match:${target.id}`;
  return target?.kind === 'invite' ? `invite:${target.id}` : `notification:${item.id}`;
}

/** Keep the latest unread update for each match, preserving server order on ties. */
export function pendingNotifications(items: InAppNotification[], baseUrl: string): InAppNotification[] {
  const byMatch = new Map<string, InAppNotification>();
  for (const item of items.filter(item => !item.read_at).sort((left, right) => Date.parse(right.created_at) - Date.parse(left.created_at))) {
    const key = notificationMatchKey(item, baseUrl);
    if (!byMatch.has(key)) byMatch.set(key, item);
  }
  return [...byMatch.values()];
}

export function notificationIsForMatch(item:InAppNotification, matchId:string, inviteCode:string|null|undefined, baseUrl:string):boolean {
  if(item.match_id)return item.match_id===matchId;
  const target=notificationTarget(item.url,baseUrl);
  if(target?.kind==='match'||target?.kind==='rematch')return target.id===matchId;
  return target?.kind==='invite'&&target.id===inviteCode;
}

/** A confirmed human move that hands control to a different human player. */
export function handsTurnToOpponent(before: Match, after: Match, userId: string): boolean {
  if (before.localMode || after.localMode || before.match_kind && before.match_kind !== 'multiplayer' || after.match_kind && after.match_kind !== 'multiplayer' || before.id !== after.id || before.status !== 'ongoing' || after.status !== 'ongoing' || after.move_count <= before.move_count) return false;
  const humans = before.players.filter(player => player.kind === 'human' && player.active !== false && player.user_id);
  const own = humans.find(player => player.user_id === userId);
  if (!own || humans.length < 2 || !before.turn_of_player_indices?.includes(own.player_index) || after.turn_of_player_indices?.includes(own.player_index)) return false;
  return after.players.some(player => player.kind === 'human' && player.active !== false && player.user_id && player.user_id !== userId && after.turn_of_player_indices?.includes(player.player_index));
}

/** Notification links only navigate within this server's player app. */
export function notificationTarget(raw: string, baseUrl: string): {kind: 'match' | 'invite' | 'rematch' | 'chat' | 'friend' | 'feedback' | 'tournament'; id: string} | null {
  try {
    const base = new URL(baseUrl), url = new URL(raw, base);
    if (url.origin !== base.origin || url.username || url.password) return null;
    const invitePath = /^\/match\/([a-z]+)\/?$/.exec(url.pathname) || /^\/i\/([^/]+)$/.exec(url.pathname);
    if (invitePath) return {kind: 'invite', id: decodeURIComponent(invitePath[1])};
    const tournament = /^\/tournament\/([a-z0-9]+(?:-[a-z0-9]+)*)\/?$/.exec(url.pathname);
    if (tournament && tournament[1].length<=64) return {kind:'tournament',id:tournament[1]};
    if (!['/', '/portal', '/static/portal.html', '/static/app/', '/static/app/index.html'].includes(url.pathname)) return null;
    const fragment = new URLSearchParams(url.hash.slice(1));
    const feedback=fragment.get('feedback');
    if(feedback&&/^[a-f0-9]{32}$/.test(feedback))return {kind:'feedback',id:feedback};
    const friend = fragment.get('friend');
    if (friend && /^[a-zA-Z0-9_-]{1,128}$/.test(friend)) return {kind:'friend',id:friend};
    const chat=fragment.get('chat');
    if(chat&&/^[a-f0-9]{64}$/.test(chat))return {kind:'chat',id:chat};
    const rematch = fragment.get('rematch') || url.searchParams.get('rematch');
    if (rematch) return {kind: 'rematch', id: rematch};
    const invite = fragment.get('invite') || url.searchParams.get('invite');
    const match = fragment.get('match') || url.searchParams.get('match');
    if (invite) return {kind: 'invite', id: invite};
    if (match) return {kind: 'match', id: match};
  } catch { /* Malformed and foreign links remain inert. */ }
  return null;
}

/** Exact message identified by a server-issued private inbox link. */
export function chatReceipt(raw:string,base:string) {
  const target=notificationTarget(raw,base);
  if(target?.kind!=='chat')return null;
  const fragment=new URLSearchParams(new URL(raw,base).hash.slice(1));
  const sender=fragment.get('sender'),id=fragment.get('message');
  return sender&&id&&/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)?{room:target.id,sender,id}:null;
}
