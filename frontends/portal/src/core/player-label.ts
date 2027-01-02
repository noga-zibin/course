import {copyText,getLocale,t} from '../platform/i18n';
import type {Account,Match,Player,PortalState} from './types';

export function isAccountUser(account: Account | null, userId?: string | null): boolean {
  return Boolean(account && userId && (userId === account.id || userId === account.canonical_user_id));
}

export function onlinePlayerIndex(match: Match, account: Account | null): number | null {
  if (!account) return null;
  if (match.community_match) return match.community_player_index ?? null;
  return match.players.find(player => isAccountUser(account, player.user_id) && player.active !== false)?.player_index ?? null;
}

type LabelContext = Pick<PortalState,'account'|'profiles'|'network'>;

export function matchPlayerLabel(player: Player, portal: LabelContext): string {
  return resolvedPlayerLabel(player,portal) ?? t('ui.state.loading',{},'Loading…');
}

function resolvedPlayerLabel(player: Player, portal: LabelContext): string | undefined {
  if(player.name)return player.name;
  const userId=player.user_id;
  if(userId){
    const name=portal.profiles[userId]?.display_name||(
      userId===portal.account?.id||userId===portal.account?.canonical_user_id?portal.account?.display_name:undefined
    );
    if(name)return name;
    if(portal.network&&player.kind==='human'&&player.active!==false)return;
  }
  return copyText(player.kind==='computer'?'Computer {v0}':'Player {v0}',{v0:player.player_index+1});
}

export function matchSeatLabel(index: number): string {
  return copyText('Seat {v0}',{v0:index+1},getLocale()==='en'?undefined:'#{v0}');
}

const nameKey = (name:string) => name.normalize('NFC').trim().replace(/\s+/g,' ').toLowerCase();

// An invite or rematch can put someone named "Player 1" in seat two.
// Only qualify Portal copy. Games and profiles still receive the original name.
type Roster = {players: readonly Player[]; portal: LabelContext};
export function seatForName(name:string, index:number, roster?:Roster): string | undefined {
  const key=nameKey(name);
  if(roster && roster.players.some(other=>{
    if(other.player_index===index || other.vacant)return false;
    const label=resolvedPlayerLabel(other,roster.portal);
    if(label===undefined)return false;
    // A typed name can also match the label generated for another seat.
    return nameKey(label)===key || (key.endsWith(')') &&
      nameKey(`${label} (${matchSeatLabel(other.player_index)})`)===key);
  }))return matchSeatLabel(index);
  const number=key.match(/\d+/)?.[0];
  if(!number || Number(number)===index+1)return;
  if(key===`player ${number}` || key===nameKey(copyText('Player {v0}',{v0:number})) ||
    key===nameKey(t('ui.match.player_n',{number},'Player {number}')))return matchSeatLabel(index);
}

export function qualifiedPlayerName(name:string, index:number, roster?:Roster): string {
  const seat=seatForName(name,index,roster);
  return seat?`${name} (${seat})`:name;
}
