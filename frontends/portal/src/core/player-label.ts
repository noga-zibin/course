import {copyText,t} from '../platform/i18n';
import type {Match,Player,PortalState} from './types';

export function onlinePlayerIndex(match: Match, userId?: string): number | null {
  if (!userId) return null;
  if (match.community_match) return match.community_player_index ?? null;
  return match.players.find(player => player.user_id === userId && player.active !== false)?.player_index ?? null;
}

export function matchPlayerLabel(player: Player, portal: Pick<PortalState,'account'|'profiles'|'network'>): string {
  if(player.name)return player.name;
  const userId=player.user_id;
  if(userId){
    const name=portal.profiles[userId]?.display_name||(
      userId===portal.account?.id||userId===portal.account?.canonical_user_id?portal.account?.display_name:undefined
    );
    if(name)return name;
    if(portal.network&&player.kind==='human'&&player.active!==false)return t('ui.state.loading',{},'Loading…');
  }
  return copyText(player.kind==='computer'?'Computer {v0}':'Player {v0}',{v0:player.player_index+1});
}
