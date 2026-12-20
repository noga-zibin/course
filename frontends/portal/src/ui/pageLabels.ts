import type {DrawerItemId} from '../core/presentation';
import {copyText,t} from '../platform/i18n';

// Resolve labels at render time so the drawer and page follow the current locale.
export const pageLabels = {
  back:()=>t('ui.walkthrough.back',{},'← Back').replace(/[←→]/g,'').trim(),
  forward: () => copyText('Next page'),
  games: () => t('ui.portal.nav_games', {}, 'Games'),
  matches: () => t('ui.portal.nav_matches', {}, 'Matches'),
  chats: () => copyText('Chats'),
  calls: () => copyText('Calls'),
  'daily-seed': () => copyText('Daily Challenge'),
  streak: () => copyText('Challenges & Rankings'),
  leaderboard: () => copyText('Leaderboard'),
  record: () => copyText('Achievements'),
  notifications: () => copyText('Notifications'),
  store: () => t('ui.nav.store', {}, 'Store'),
  account: (signedIn: boolean) => signedIn ? copyText('Account menu') : t('ui.auth.log_in', {}, 'Log in'),
  build: () => copyText('Build'),
  approvals: () => copyText('Approvals'),
  analytics: () => copyText('Analytics'),
} satisfies Record<DrawerItemId | 'approvals' | 'analytics' | 'back' | 'forward', (signedIn: boolean) => string>;
