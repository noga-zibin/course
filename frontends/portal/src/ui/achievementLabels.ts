import {copyText} from '../platform/i18n';
import type {PassTierState} from '../core/feature-bundle';

// Stable IDs let the app localize requirements even when the server
// runs a different release. Unknown milestones keep their supplied label.
const requirements: Record<string,string> = {
  'first-match': 'Play your first match',
  'first-win': 'Win your first game',
  'three-games': 'Play 3 different games',
  'five-wins': 'Win 5 games',
  'three-day-streak': 'Reach a 3-day streak',
  'ten-wins': 'Win 10 games',
  'five-games': 'Play 5 different games',
  'seven-day-streak': 'Reach a 7-day streak',
  'twenty-five-wins': 'Win 25 games',
  'ten-games': 'Play 10 different games',
  'fifty-wins': 'Win 50 games',
  'ten-matches': 'Play 10 multiplayer matches',
  'hundred-matches': 'Play 100 multiplayer matches',
  'world-tour': 'Play 25 different multiplayer games',
  'play-friend': 'Finish a multiplayer match with a friend',
  'invite': 'Bring a player to BuildPlay with your invitation',
  'design': 'Start a new game design in Build',
  'publish': 'Publish a new game through Build',
  'audience': 'Have another player ranked in a game you created',
  'applause': 'Receive two likes on a game you created',
  'wardrobe': 'Unlock a cosmetic',
  'collector': 'Earn five other badges',
};

export function requirement(badge:PassTierState) {
  return copyText(requirements[badge.id] || badge.name);
}

export function reward(badge:PassTierState) {
  return badge.reward_tokens ? '+'+copyText('{tokens} tokens',{tokens:badge.reward_tokens}) : copyText(badge.reward_name);
}
