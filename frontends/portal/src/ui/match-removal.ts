import type {Match} from '../core/types';
import {copyText} from '../platform/i18n';

// The match menu, list and selection dialog must describe the same action.
export function removalExplanation(match:Match,local:boolean,owner:boolean) {
  if(local)return copyText('This deletes your match from your account and this device.');
  if(match.status==='over')return copyText('This removes the match from your list. Other players can still see it.');
  if(match.status==='waiting_for_players'){
    if(owner&&!match.random_opponent)return copyText('Leaving closes this lobby for everyone and refunds any tokens.');
    return copyText('Your seat will become available to another player.');
  }
  return copyText('You’ll give up your seat in this match.');
}
