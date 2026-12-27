import {copyText} from '../platform/i18n';
import type {PassTierState} from '../core/feature-bundle';

// Stable IDs let the app localize requirements even when the server
// runs a different release. Unknown milestones keep their supplied label.
const requirements: Record<string,string | readonly [key:string, fallback:string]> = {
  'first-match': ['Play your first match', 'Finish your first multiplayer match'],
  'first-win': ['Win your first game', 'Win your first multiplayer match'],
  'three-games': ['Play 3 different games', 'Finish multiplayer matches in 3 different games'],
  'five-wins': ['Win 5 games', 'Win 5 multiplayer matches'],
  'three-day-streak': 'Reach a 3-day streak',
  'ten-wins': ['Win 10 games', 'Win 10 multiplayer matches'],
  'five-games': ['Play 5 different games', 'Finish multiplayer matches in 5 different games'],
  'seven-day-streak': 'Reach a 7-day streak',
  'twenty-five-wins': ['Win 25 games', 'Win 25 multiplayer matches'],
  'ten-games': ['Play 10 different games', 'Finish multiplayer matches in 10 different games'],
  'fifty-wins': ['Win 50 games', 'Win 50 multiplayer matches'],
  'ten-matches': ['Play 10 multiplayer matches', 'Finish 10 multiplayer matches'],
  'hundred-matches': ['Play 100 multiplayer matches', 'Finish 100 multiplayer matches'],
  'world-tour': ['Play 25 different multiplayer games', 'Finish multiplayer matches in 25 different games'],
  'play-friend': 'Finish a multiplayer match with a friend',
  'invite': 'Bring a player to BuildPlay with your invitation',
  'design': 'Start a new game design in Build',
  'publish': 'Publish a new game through Build',
  'audience': ['Have another player ranked in a game you created', 'Have another player earn a ranking in a game you created. They need at least 5 rated matches.'],
  'applause': 'Receive two likes on a game you created',
  'wardrobe': 'Unlock a cosmetic',
  'collector': 'Earn five other badges',
};

export function requirement(badge:PassTierState) {
  const label=requirements[badge.id] || badge.name;
  return typeof label==='string' ? copyText(label) : copyText(label[0], {}, label[1]);
}

export function reward(badge:PassTierState) {
  return badge.reward_tokens ? '+'+copyText('{tokens} tokens',{tokens:badge.reward_tokens}) : copyText(badge.reward_name);
}
