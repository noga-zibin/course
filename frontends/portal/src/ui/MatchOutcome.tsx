import React from 'react';
import {matchOutcome} from '../core/results';
import {qualifiedPlayerName} from '../core/player-label';
import type {Match} from '../core/types';
import {copyText} from '../platform/i18n';
import {Copy,colors} from './components';
import {text,useApp} from './context';
import {DailySeedBanner} from './DailySeed';
import {matchKind} from './match-kind';

export function MatchOutcome({match,testID='match-outcome',compact=false}:{match:Match;testID?:string;compact?:boolean}) {
  const {p}=useApp();
  // A shared local device names the winner. A computer practice has one human
  // viewer even when that player is using the app without an account.
  const kind=matchKind(match);
  const viewer=kind==='pass_and_play'&&match.players.length>1?null:kind==='computer'&&match.localMode?match.players.find(player=>player.kind==='human')?.user_id:p.account?.id;
  const outcome=matchOutcome(match,viewer);if(!outcome)return null;
  const labels={win:['ui.match.you_won','You won'],loss:['ui.match.you_lost','You lost'],defeat:['ui.match.defeat','Defeat'],draw:['ui.match.draw','Draw'],early:['ui.match.ended_early','Ended early'],unknown:['ui.match.result_unavailable','Result unavailable'],finished:['end_reason.finished','Finished'],winner:['ui.match.won','{name} won']} as const;
  const [key,fallback]=labels[outcome.kind];
  const winners=outcome.winners??(outcome.winner===undefined?[]:[outcome.winner]);
  const names=winners.map(index=>{
    const player=match.players.find(seat=>seat.player_index===index);
    const name=player?.name||(player?.user_id?p.profiles[player.user_id]?.display_name:null)||text(p,'ui.match.player_n','Player {number}',{number:index+1});
    return qualifiedPlayerName(name,index,{players:match.players,portal:p});
  });
  const name=names.join(', ');
  // A long shared-player name can use both lines of the compact result.
  // Put the result first so it stays visible when the name is truncated.
  let label=compact&&outcome.kind==='winner'
    ?copyText('Winner: {v0}',{v0:name})
    :outcome.kind==='early'&&match.end_reason==='timed_out'
      ?copyText('Time expired')
      :text(p,key,fallback,{name});
  if(match.outcome?.kind==='win'&&outcome.kind==='loss')label+=' · '+text(p,'ui.match.won','{name} won',{name});
  if(match.pending||match.conflict)label+=' · '+text(p,'ui.match.awaiting_sync','awaiting sync');
  return <><Copy testID={testID} accessibilityLiveRegion="polite" numberOfLines={compact?2:undefined} style={{...(compact?{lineHeight:19}:{}),fontWeight:'700',color:outcome.kind==='win'?colors.accent:outcome.kind==='loss'||outcome.kind==='defeat'?colors.error:outcome.kind==='draw'?colors.purple:colors.muted}}>{label}</Copy><DailySeedBanner match={match}/></>;
}
